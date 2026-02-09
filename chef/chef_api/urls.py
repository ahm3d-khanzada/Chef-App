# chef_api/urls.py
from django.urls import path
from .views import (
    ChatWithChefView,
    PostRecipeView,
    RecipeListView,
    RateRecipeView,
    RecipeDetailView
)

urlpatterns = [
    # Real-time streaming chat with AI chef (SSE)
    path('chat/', ChatWithChefView.as_view(), name='chat_chef'),

    # Create new recipe from chat thread (supports image upload)
    path('recipes/post/', PostRecipeView.as_view(), name='post_recipe'),

    # List all recipes (with pagination + filters: diet_type, search, min_rating)
    path('recipes/', RecipeListView.as_view(), name='recipe_list'),

    # Rate a specific recipe
    path('recipes/<int:pk>/rate/', RateRecipeView.as_view(), name='rate_recipe'),

    # Detail view: GET (view), PATCH (update), DELETE (delete) — owner only
    path('recipes/<int:pk>/', RecipeDetailView.as_view(), name='recipe_detail'),
]