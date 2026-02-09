# chef_api/views.py
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import status
from rest_framework.generics import RetrieveUpdateDestroyAPIView
from django.http import StreamingHttpResponse
from django.db.models import Q
from rest_framework.pagination import PageNumberPagination
from langchain_core.messages import AIMessage, HumanMessage

from .serializers import RecipeSerializer, RatingSerializer
from .models import Recipe, Rating
from .langgraph_setup import astream_chef_graph, llm, graph
from .rag_utils import rag_instance

# Import Celery task conditionally (for environments without Celery)
try:
    from chef_api.tasks import ingest_recipe_to_rag
    CELERY_AVAILABLE = True
except ImportError:
    CELERY_AVAILABLE = False
    print("⚠️ Warning: Celery not available, RAG ingestion will be synchronous")


class ChatWithChefView(APIView):
    """
    POST: Send message to AI chef → streams response (SSE)
    Supports resuming chat with thread_id and context from existing recipe.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        message = request.data.get('message')
        thread_id = request.data.get('thread_id')
        recipe_id = request.data.get('recipe_id')

        if not message:
            return Response(
                {"error": "Message is required"}, 
                status=status.HTTP_400_BAD_REQUEST
            )

        user_id = request.user.id
        recipe_context = []

        # Load context from existing recipe (if provided)
        if recipe_id:
            try:
                recipe = Recipe.objects.get(id=recipe_id, user=request.user)
                
                # Convert stored chat history to LangChain messages
                for m in recipe.chat_history:
                    role = m.get('role', '').lower()
                    content = m.get('content', '')
                    
                    if role in ['user', 'human']:
                        recipe_context.append(HumanMessage(content=content))
                    elif role in ['assistant', 'ai']:
                        recipe_context.append(AIMessage(content=content))
                        
            except Recipe.DoesNotExist:
                return Response(
                    {"error": "Recipe not found or not owned by you"}, 
                    status=status.HTTP_404_NOT_FOUND
                )
            except Exception as e:
                return Response(
                    {"error": f"Failed to load recipe context: {str(e)}"}, 
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )

        async def stream_gen():
            """Async generator for SSE streaming"""
            try:
                async for chunk in astream_chef_graph(
                    input_msg=message,
                    user_id=user_id,
                    thread_id=thread_id,
                    recipe_context=recipe_context
                ):
                    yield f"data: {chunk}\n\n"  # SSE format
            except Exception as e:
                import json
                import traceback
                error_msg = json.dumps({
                    "type": "error",
                    "message": f"Stream error: {str(e)}",
                    "error_type": type(e).__name__
                })
                print(f"❌ Streaming error in view: {traceback.format_exc()}")
                yield f"data: {error_msg}\n\n"

        return StreamingHttpResponse(
            stream_gen(),
            content_type='text/event-stream',
            headers={
                'Cache-Control': 'no-cache',
                'X-Accel-Buffering': 'no',  # Disable nginx buffering
            }
        )


class PostRecipeView(APIView):
    """
    POST: Create new recipe from chat thread (supports image upload)
    Triggers background Celery task for RAG ingestion.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        thread_id = request.data.get('thread_id')
        title = request.data.get('title')
        image = request.FILES.get('image')

        if not thread_id or not title:
            return Response(
                {"error": "thread_id and title are required"}, 
                status=status.HTTP_400_BAD_REQUEST
            )

        if len(title) < 5:
            return Response(
                {"error": "Title must be at least 5 characters long"}, 
                status=status.HTTP_400_BAD_REQUEST
            )

        config = {"configurable": {"thread_id": thread_id}}
        
        try:
            state = graph.get_state(config)
            
            if not state or not state.values.get("messages"):
                return Response(
                    {"error": "No conversation found for this thread_id"}, 
                    status=status.HTTP_400_BAD_REQUEST
                )
                
        except Exception as e:
            return Response(
                {"error": f"Invalid or expired thread_id: {str(e)}"}, 
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            # Convert LangChain messages to serializable format
            chat_history = []
            for msg in state.values["messages"]:
                if isinstance(msg, HumanMessage):
                    chat_history.append({
                        "role": "user",
                        "content": msg.content
                    })
                elif isinstance(msg, AIMessage):
                    chat_history.append({
                        "role": "assistant",
                        "content": msg.content
                    })

            # Summarize chat history
            summary_prompt = (
                "Summarize this cooking conversation into a structured recipe with:\n"
                "1. Brief description\n"
                "2. Ingredients list\n"
                "3. Step-by-step instructions\n"
                "4. Cooking tips\n\n"
                "Keep it clear and well-organized."
            )
            summary = llm.invoke(
                state.values["messages"] + [HumanMessage(content=summary_prompt)]
            ).content

            # Create recipe
            recipe = Recipe(
                user=request.user,
                title=title,
                summary=summary,
                chat_history=chat_history,
                image=image,
                diet_type=getattr(request.user, 'diet_type', 'balanced')
            )
            recipe.save()

            # ──────────────────────────────────────────────────────────────
            # Trigger RAG ingestion (Celery if available, else synchronous)
            # ──────────────────────────────────────────────────────────────
            if CELERY_AVAILABLE:
                ingest_recipe_to_rag.delay(recipe.id, request.user.id, thread_id)
            else:
                # Fallback: synchronous ingestion
                try:
                    rag_instance.ingest_chat_from_graph(
                        chat_history, 
                        request.user.id, 
                        thread_id
                    )
                except Exception as e:
                    print(f"⚠️ RAG ingestion error: {e}")
            # ──────────────────────────────────────────────────────────────

            return Response(
                RecipeSerializer(recipe).data, 
                status=status.HTTP_201_CREATED
            )
            
        except Exception as e:
            import traceback
            print(f"❌ Recipe creation error: {traceback.format_exc()}")
            return Response(
                {"error": f"Failed to create recipe: {str(e)}"}, 
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class RecipeListView(APIView):
    """
    GET: List all recipes with filters & pagination
    """
    permission_classes = [IsAuthenticated]
    pagination_class = PageNumberPagination

    def get(self, request):
        queryset = Recipe.objects.all()

        # Filters
        diet_type = request.query_params.get('diet_type')
        search = request.query_params.get('search')
        min_rating = request.query_params.get('min_rating', '0')

        try:
            min_rating = float(min_rating)
        except ValueError:
            min_rating = 0.0

        if diet_type:
            queryset = queryset.filter(diet_type=diet_type)
            
        if search:
            queryset = queryset.filter(
                Q(title__icontains=search) | Q(summary__icontains=search)
            )
            
        queryset = queryset.filter(average_rating__gte=min_rating)

        # Pagination
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(queryset, request)
        
        if page is not None:
            serializer = RecipeSerializer(page, many=True)
            return paginator.get_paginated_response(serializer.data)
        
        serializer = RecipeSerializer(queryset, many=True)
        return Response(serializer.data)


class RateRecipeView(APIView):
    """
    POST: Rate a recipe (1–5 stars)
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        try:
            recipe = Recipe.objects.get(pk=pk)
        except Recipe.DoesNotExist:
            return Response(
                {"error": "Recipe not found"}, 
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = RatingSerializer(data=request.data)
        
        if serializer.is_valid():
            Rating.objects.update_or_create(
                user=request.user,
                recipe=recipe,
                defaults={'stars': serializer.validated_data['stars']}
            )
            
            # Refresh recipe to get updated average
            recipe.refresh_from_db()
            
            return Response({
                "success": "Rated successfully",
                "recipe_id": recipe.id,
                "your_rating": serializer.validated_data['stars'],
                "average_rating": round(recipe.average_rating, 1),
                "rating_count": recipe.rating_count
            }, status=status.HTTP_200_OK)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class RecipeDetailView(RetrieveUpdateDestroyAPIView):
    """
    GET / PATCH / DELETE: View, update, or delete your own recipe
    - Update supports changing title, chat_history (re-summarizes), image, etc.
    - Triggers background RAG re-ingestion on chat_history change
    """
    permission_classes = [IsAuthenticated]
    serializer_class = RecipeSerializer
    queryset = Recipe.objects.all()

    def get_queryset(self):
        # Only allow owner to access
        return self.queryset.filter(user=self.request.user)

    def perform_update(self, serializer):
        instance = serializer.save()
        chat_history_updated = False

        # Check if chat_history was updated
        if 'chat_history' in self.request.data:
            chat_history_updated = True
            
            # Convert chat history to LangChain messages for summarization
            chat_history_msgs = []
            for m in instance.chat_history:
                role = m.get('role', '').lower()
                content = m.get('content', '')
                
                if role in ['assistant', 'ai']:
                    chat_history_msgs.append(AIMessage(content=content))
                else:
                    chat_history_msgs.append(HumanMessage(content=content))
            
            # Re-summarize
            try:
                summary_prompt = (
                    "Re-summarize this updated recipe conversation into a structured format with:\n"
                    "1. Description\n"
                    "2. Ingredients\n"
                    "3. Instructions\n"
                    "4. Tips"
                )
                instance.summary = llm.invoke(
                    [HumanMessage(content=summary_prompt)] + chat_history_msgs
                ).content
                instance.save(update_fields=['summary'])
            except Exception as e:
                print(f"⚠️ Re-summarization error: {e}")

        # ──────────────────────────────────────────────────────────────
        # Re-ingest to RAG if chat history was updated
        # ──────────────────────────────────────────────────────────────
        if chat_history_updated:
            thread_id = f"updated_{instance.id}"
            
            if CELERY_AVAILABLE:
                ingest_recipe_to_rag.delay(instance.id, self.request.user.id, thread_id)
            else:
                try:
                    rag_instance.ingest_chat_from_graph(
                        instance.chat_history,
                        self.request.user.id,
                        thread_id
                    )
                except Exception as e:
                    print(f"⚠️ RAG re-ingestion error: {e}")
        # ──────────────────────────────────────────────────────────────

    def perform_destroy(self, instance):
        """Delete recipe and return proper response"""
        instance.delete()