from celery import shared_task
from .models import Recipe
from .rag_utils import rag_instance

@shared_task
def ingest_recipe_to_rag(recipe_id: int, user_id: int, thread_id: str):
    """
    Celery task to ingest recipe chat history into RAG system.
    
    Args:
        recipe_id: ID of the recipe to ingest
        user_id: ID of the user who owns the recipe
        thread_id: Thread ID for the conversation
    """
    try:
        recipe = Recipe.objects.get(id=recipe_id)
        
        # Use ingest_chat_from_graph with correct parameter name
        chunks_added = rag_instance.ingest_chat_from_graph(
            messages=recipe.chat_history,  # Changed from chat_history to messages
            user_id=user_id,
            thread_id=thread_id or f"recipe_{recipe_id}"
        )
        
        print(f"✅ Success: RAG ingestion for recipe {recipe_id} - {chunks_added} chunks added")
        return {
            "status": "success",
            "recipe_id": recipe_id,
            "chunks_added": chunks_added
        }
        
    except Recipe.DoesNotExist:
        error_msg = f"❌ Recipe {recipe_id} not found"
        print(error_msg)
        return {
            "status": "error",
            "message": error_msg
        }
        
    except Exception as e:
        error_msg = f"❌ RAG task failed for recipe {recipe_id}: {str(e)}"
        print(error_msg)
        return {
            "status": "error",
            "message": error_msg
        }