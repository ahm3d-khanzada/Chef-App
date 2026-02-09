# chef_api/langgraph_setup.py
from typing import TypedDict, Annotated, List, Optional, AsyncGenerator
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage, RemoveMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.store.postgres import PostgresStore
from django.conf import settings
from django.contrib.auth import get_user_model
from asgiref.sync import sync_to_async
import uuid
import json
import traceback
import asyncio
from langgraph.graph.message import add_messages
from chef_api.tools import (
    rag_retrieve,
    post_recipe_tool,
    list_recipes_tool,
    rate_recipe_tool
)

User = get_user_model()

# ─────────────────────────────────────────────────────────────
# System Prompt
# ─────────────────────────────────────────────────────────────
SYSTEM_PROMPT_TEMPLATE = """
You are an AI chef bot guiding cooking step-by-step. Personalize using user profile: {user_profile}.
Use tools when appropriate. After each major cooking step, pause and ask: 'Are you done? Reply yes to proceed.'
At the end of a full recipe, suggest 3 follow-up questions the user might ask.
Be friendly, encouraging, and precise.
"""

# ─────────────────────────────────────────────────────────────
# State Definition
# ─────────────────────────────────────────────────────────────
class ChefState(TypedDict):
    messages: Annotated[List[BaseMessage], add_messages]  # Short-term memory
    user_profile: dict  # Long-term memory (includes user_id)
    thread_id: str      # For persistence & tool calls
    current_step: Optional[str]
    is_done: bool

# ─────────────────────────────────────────────────────────────
# LLM & Tools
# ─────────────────────────────────────────────────────────────
llm = ChatOpenAI(model="gpt-4o-mini", temperature=0.7, max_tokens=600, streaming=True)

tools = [rag_retrieve, post_recipe_tool, list_recipes_tool, rate_recipe_tool]
llm_with_tools = llm.bind_tools(tools)

# ─────────────────────────────────────────────────────────────
# Nodes
# ─────────────────────────────────────────────────────────────
def agent_node(state: ChefState) -> dict:
    """Main agent: decides what to say or which tool to call."""
    profile_str = ", ".join([f"{k}={v}" for k, v in state["user_profile"].items()])
    system_msg = HumanMessage(content=SYSTEM_PROMPT_TEMPLATE.format(user_profile=profile_str))
    messages = [system_msg] + state["messages"]

    try:
        response: AIMessage = llm_with_tools.invoke(messages)

        # If model wants to call tools → let ToolNode handle it
        if response.tool_calls:
            return {"messages": [response]}

        # Check for cooking step → update state
        if any(word in response.content.lower() for word in ["step", "boil", "chop", "mix", "bake", "fry", "done?"]):
            return {
                "messages": [response],
                "current_step": response.content,
                "is_done": False
            }

        return {"messages": [response]}

    except Exception as e:
        return {"messages": [AIMessage(content=f"Oops, something went wrong: {str(e)}")]}


def hitl_node(state: ChefState) -> dict:
    """Handle human-in-the-loop pause."""
    last_msg = state["messages"][-1] if state["messages"] else None
    if last_msg and isinstance(last_msg, HumanMessage):
        content = last_msg.content.lower().strip()
        if content.startswith("y") or content in ["yes", "yep", "ok", "sure", "go ahead"]:
            return {"is_done": True}
    
    return state


SUMMARY_THRESHOLD = 12  # messages before summarizing
def summarize_node(state: ChefState) -> dict:
    """Compress long conversations to save tokens."""
    if len(state["messages"]) <= SUMMARY_THRESHOLD:
        return state

    try:
        summary_prompt = "Summarize the entire conversation so far in 3–5 concise sentences:"
        recent = state["messages"][-SUMMARY_THRESHOLD:]
        summary = llm.invoke([HumanMessage(content=summary_prompt)] + recent).content

        removes = [
            RemoveMessage(id=m.id)
            for m in state["messages"][:-SUMMARY_THRESHOLD]
            if hasattr(m, "id") and m.id
        ]

        return {
            "messages": removes + [AIMessage(content=f"[Conversation Summary]: {summary}")]
        }
    except Exception as e:
        print(f"Summarization error: {e}")
        return state  # fallback: keep everything if summarization fails


tool_node = ToolNode(tools=tools)

# ─────────────────────────────────────────────────────────────
# Build Graph
# ─────────────────────────────────────────────────────────────
workflow = StateGraph(state_schema=ChefState)

workflow.add_node("agent", agent_node)
workflow.add_node("tools", tool_node)
workflow.add_node("hitl", hitl_node)
workflow.add_node("summarize", summarize_node)

workflow.set_entry_point("agent")

# Routing
workflow.add_conditional_edges("agent", tools_condition, {"tools": "tools", END: "hitl"})
workflow.add_edge("tools", "summarize")
workflow.add_edge("summarize", "hitl")
workflow.add_conditional_edges(
    "hitl",
    lambda s: "agent" if s.get("is_done", False) else END
)

# ─────────────────────────────────────────────────────────────
# Persistence – PostgresSaver and PostgresStore
# ─────────────────────────────────────────────────────────────
conn_string = (
    f"postgresql://{settings.DATABASES['default']['USER']}:{settings.DATABASES['default']['PASSWORD']}"
    f"@{settings.DATABASES['default']['HOST']}:{settings.DATABASES['default']['PORT']}/{settings.DATABASES['default']['NAME']}"
)

# Enter the context manager to get the actual saver instance
checkpointer_cm = PostgresSaver.from_conn_string(conn_string)
checkpointer = checkpointer_cm.__enter__()

ltm_store_cm = PostgresStore.from_conn_string(conn_string)
ltm_store = ltm_store_cm.__enter__()

# Setup tables if they don't exist
try:
    checkpointer.setup()
    ltm_store.setup()
    print("✅ LangGraph PostgreSQL tables initialized")
except Exception as e:
    print(f"⚠️ LangGraph tables may already exist or setup failed: {e}")

# Compile graph - PostgresSaver is sync-only
graph = workflow.compile(checkpointer=checkpointer, store=ltm_store)

# ─────────────────────────────────────────────────────────────
# Async Streaming Runner – used by Django views
# ─────────────────────────────────────────────────────────────
async def astream_chef_graph(
    input_msg: str,
    user_id: int,
    thread_id: Optional[str] = None,
    recipe_context: Optional[List[BaseMessage]] = None
) -> AsyncGenerator[str, None]:
    """
    Streams JSON lines (SSE compatible) using sync graph.stream() wrapped in async.
    
    PostgresSaver only supports synchronous operations, so we use sync_to_async
    to wrap the blocking stream() call.
    """
    if not thread_id:
        thread_id = f"user_{user_id}_chat_{uuid.uuid4().hex[:8]}"

    config = {"configurable": {"thread_id": thread_id}}

    # Long-term memory: user profile
    user_profile = {"user_id": user_id, "diet_type": "balanced"}
    ns = ("users", str(user_id), "profile")
    
    try:
        # Proper async handling of ltm_store operations
        def search_store():
            try:
                items = list(ltm_store.search(ns))
                return items
            except Exception as e:
                print(f"Store search error: {e}")
                return []
        
        items = await sync_to_async(search_store)()
        
        if items:
            user_profile = items[0].value.get("data", user_profile)
        else:
            try:
                user = await sync_to_async(User.objects.get)(id=user_id)
                user_profile = {
                    "user_id": user_id,
                    "diet_type": getattr(user, 'diet_type', 'balanced'),
                    "allergies": getattr(user, 'allergies', 'none'),
                    "health_goal": getattr(user, 'health_goal', 'general')
                }
                # Save to store
                def put_store():
                    try:
                        ltm_store.put(ns, "profile", {"data": user_profile})
                    except Exception as e:
                        print(f"Store put error: {e}")
                
                await sync_to_async(put_store)()
            except User.DoesNotExist:
                print(f"User {user_id} not found, using default profile")
    except Exception as e:
        print(f"Error loading user profile: {e}")
        print(traceback.format_exc())

    # Initial input
    inputs = {
        "messages": [HumanMessage(content=input_msg)],
        "user_profile": user_profile,
        "thread_id": thread_id,
        "is_done": False,
        "current_step": None
    }

    if recipe_context:
        inputs["messages"] = recipe_context + inputs["messages"]

    # Use SYNC graph.stream() wrapped in async
    # This is the correct approach for PostgresSaver
    try:
        def run_sync_stream():
            """Run the synchronous stream in a thread-safe way"""
            chunks = []
            try:
                # Use stream_mode="updates" to get node outputs
                for chunk in graph.stream(inputs, config=config, stream_mode="updates"):
                    chunks.append(chunk)
            except Exception as e:
                print(f"Error in sync stream: {e}")
                print(traceback.format_exc())
                chunks.append({"error": str(e)})
            return chunks
        
        # Run the sync stream in a thread pool
        chunks = await sync_to_async(run_sync_stream)()
        
        # Process and yield chunks
        for chunk in chunks:
            try:
                if "error" in chunk:
                    yield json.dumps({
                        "type": "error",
                        "message": chunk["error"]
                    }) + "\n"
                    continue
                
                # Process each node's output
                for node_name, node_output in chunk.items():
                    # Extract messages from node output
                    if "messages" in node_output:
                        messages = node_output["messages"]
                        if not isinstance(messages, list):
                            messages = [messages]
                        
                        for msg in messages:
                            if isinstance(msg, AIMessage) and msg.content:
                                yield json.dumps({
                                    "type": "content",
                                    "content": msg.content,
                                    "node": node_name
                                }) + "\n"
                            
                            # Check for tool calls
                            if isinstance(msg, AIMessage) and hasattr(msg, "tool_calls") and msg.tool_calls:
                                for tool_call in msg.tool_calls:
                                    yield json.dumps({
                                        "type": "tool_call",
                                        "tool": tool_call.get("name", "unknown"),
                                        "args": tool_call.get("args", {})
                                    }) + "\n"
                    
                    # Check for pause condition
                    if "current_step" in node_output:
                        current_step = node_output.get("current_step")
                        is_done = node_output.get("is_done", False)
                        
                        if current_step and not is_done:
                            yield json.dumps({
                                "type": "pause",
                                "message": "Are you done with this step?",
                                "details": current_step,
                                "suggestions": ["yes", "no - explain again", "what temperature?", "skip this step"]
                            }) + "\n"
                            
            except Exception as inner_e:
                error_tb = traceback.format_exc()
                print(f"❌ Chunk processing error: {error_tb}")
                yield json.dumps({
                    "type": "error",
                    "message": f"Chunk processing error: {str(inner_e)}",
                    "error_type": type(inner_e).__name__
                }) + "\n"
        
    except Exception as e:
        error_tb = traceback.format_exc()
        print(f"❌ Streaming error: {error_tb}")
        yield json.dumps({
            "type": "error",
            "message": f"Streaming failed: {str(e)}",
            "error_type": type(e).__name__
        }) + "\n"

    # End of turn
    yield json.dumps({
        "type": "done",
        "message": "Turn complete. What's next?",
        "thread_id": thread_id
    }) + "\n"

# ─────────────────────────────────────────────────────────────
# Optional: Sync wrapper for testing / debugging
# ─────────────────────────────────────────────────────────────
def run_chef_graph(
    input_msg: str,
    user_id: int,
    thread_id: Optional[str] = None,
    recipe_context: Optional[List[BaseMessage]] = None
) -> dict:
    """Synchronous wrapper for testing."""
    import asyncio
    
    async def collect():
        result = ""
        async for chunk in astream_chef_graph(input_msg, user_id, thread_id, recipe_context):
            result += chunk
        return result
    
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    
    result = loop.run_until_complete(collect())
    return {"output": result}