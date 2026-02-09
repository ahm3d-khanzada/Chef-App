from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage
from django.contrib.auth import get_user_model
from chef_api.rag_utils import rag_instance
from chef_api.models import Recipe, Rating
import json
from typing import Optional, List, Dict, Any

# Shared LLM instance for summarization inside tools
llm = ChatOpenAI(model="gpt-4o-mini", temperature=0.6, max_tokens=500)

User = get_user_model()


@tool
def rag_retrieve(query: str) -> str:
    """Retrieve relevant cooking knowledge from RAG.
    
    Args:
        query: The search query to find relevant cooking information
        
    Returns:
        Formatted string with relevant cooking knowledge from the database
    """
    try:
        results = rag_instance.query(query, k=4)
        if not results:
            return "No relevant information found in the knowledge base."
        
        formatted_results = []
        for r in results:
            source_type = r['metadata'].get('source_type', 'unknown')
            content = r['content'][:300] + "..." if len(r['content']) > 300 else r['content']
            formatted_results.append(f"[{source_type.upper()}] {content}")
        
        return "\n\n".join(formatted_results)
    except Exception as e:
        return f"RAG retrieval error: {str(e)}"


@tool
def post_recipe_tool(
    title: str,
    user_id: int,
    thread_id: str,
    chat_history: str,
    summary: Optional[str] = None,
    image_url: Optional[str] = None
) -> str:
    """
    Post the current conversation as a new recipe.
    
    Args:
        title: Title of the recipe (min 5 characters)
        user_id: ID of the authenticated user
        thread_id: Current conversation thread ID
        chat_history: Full chat history as JSON string (list of dicts with role/content)
        summary: Optional pre-generated summary (if not provided, will generate one)
        image_url: Optional URL to download image from (not implemented yet)
        
    Returns:
        Success message with recipe ID or error message
    """
    try:
        user = User.objects.get(id=user_id)
        
        # Parse chat history
        try:
            chat_history_list = json.loads(chat_history) if isinstance(chat_history, str) else chat_history
        except json.JSONDecodeError:
            return "Invalid chat_history format. Expected JSON string."

        # Generate summary if not provided
        if not summary:
            summary_prompt = (
                "Summarize this cooking conversation into a structured recipe format:\n"
                "1. Recipe title\n"
                "2. Ingredients list\n"
                "3. Step-by-step instructions\n"
                "4. Cooking tips and notes\n\n"
                "Keep it concise and well-organized."
            )
            chat_text = "\n".join([
                f"{m.get('role', 'unknown')}: {m.get('content', '')}" 
                for m in chat_history_list
            ])
            summary = llm.invoke([
                HumanMessage(content=summary_prompt),
                HumanMessage(content=chat_text)
            ]).content

        recipe = Recipe(
            user=user,
            title=title,
            summary=summary,
            chat_history=chat_history_list,
            diet_type=user.diet_type if hasattr(user, 'diet_type') else "balanced",
        )

        # TODO: Image download functionality
        if image_url:
            # Future implementation:
            # import requests
            # from django.core.files.base import ContentFile
            # response = requests.get(image_url)
            # recipe.image.save(f"{title[:50]}.jpg", ContentFile(response.content))
            pass

        recipe.save()

        # Ingest the chat into RAG for future retrieval
        try:
            rag_instance.ingest_chat_from_graph(chat_history_list, user_id, thread_id)
        except Exception as e:
            print(f"RAG ingestion warning: {e}")

        return f"✅ Recipe successfully posted! Recipe ID: {recipe.id}, Title: '{recipe.title}'"

    except User.DoesNotExist:
        return "❌ Error: User not found."
    except Exception as e:
        return f"❌ Failed to post recipe: {str(e)}"


@tool
def list_recipes_tool(
    diet_type: Optional[str] = None,
    min_rating: float = 0.0,
    limit: int = 10
) -> str:
    """List recent recipes with optional filters.
    
    Args:
        diet_type: Filter by diet type (e.g., 'vegan', 'keto', 'balanced')
        min_rating: Minimum average rating (0.0 to 5.0)
        limit: Maximum number of recipes to return (default 10)
        
    Returns:
        JSON formatted string with recipe list
    """
    try:
        qs = Recipe.objects.filter(average_rating__gte=min_rating).order_by('-created_at')
        
        if diet_type:
            qs = qs.filter(diet_type=diet_type)
        
        recipes = []
        for r in qs[:limit]:
            recipes.append({
                "id": r.id,
                "title": r.title,
                "summary": r.summary[:150] + "..." if len(r.summary) > 150 else r.summary,
                "rating": round(r.average_rating, 1),
                "rating_count": r.rating_count,
                "diet_type": r.diet_type,
                "created_at": r.created_at.strftime("%Y-%m-%d")
            })
        
        if not recipes:
            return json.dumps({
                "count": 0,
                "message": "No recipes found matching your criteria.",
                "recipes": []
            }, indent=2)
        
        return json.dumps({
            "count": len(recipes),
            "recipes": recipes
        }, indent=2)
        
    except Exception as e:
        return f"Error listing recipes: {str(e)}"


@tool
def rate_recipe_tool(
    recipe_id: int,
    stars: int,
    user_id: int
) -> str:
    """Rate a recipe (1–5 stars).
    
    Args:
        recipe_id: ID of the recipe to rate
        stars: Rating from 1 to 5 stars
        user_id: ID of the user rating the recipe
        
    Returns:
        Success message or error
    """
    try:
        if not 1 <= stars <= 5:
            return "❌ Error: Stars must be between 1 and 5."

        user = User.objects.get(id=user_id)
        recipe = Recipe.objects.get(id=recipe_id)

        rating, created = Rating.objects.update_or_create(
            user=user,
            recipe=recipe,
            defaults={"stars": stars}
        )

        action = "added" if created else "updated"
        return f"✅ Successfully {action} rating for '{recipe.title}' - {stars} stars. Current average: {recipe.average_rating:.1f}/5.0"
        
    except User.DoesNotExist:
        return "❌ Error: User not found."
    except Recipe.DoesNotExist:
        return "❌ Error: Recipe not found."
    except Exception as e:
        return f"❌ Rating failed: {str(e)}"