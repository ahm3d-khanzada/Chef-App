# chef_api/admin.py
from django.contrib import admin
from django.utils.html import format_html
from .models import Recipe, Rating


@admin.register(Recipe)
class RecipeAdmin(admin.ModelAdmin):
    """
    Admin interface for Recipe model.
    """
    list_display = (
        'title',
        'user',
        'diet_type',
        'average_rating_display',
        'rating_count',
        'created_at',
        'image_preview',
    )
    list_filter = ('diet_type', 'created_at', 'average_rating')
    search_fields = ('title', 'summary', 'user__email', 'user__username')
    list_per_page = 25
    readonly_fields = ('average_rating', 'rating_count', 'created_at', 'updated_at')
    ordering = ('-created_at',)
    date_hierarchy = 'created_at'

    fieldsets = (
        ('Basic Info', {
            'fields': ('user', 'title', 'diet_type', 'image')
        }),
        ('Content', {
            'fields': ('summary', 'chat_history')
        }),
        ('Ratings & Timestamps', {
            'fields': ('average_rating', 'rating_count', 'created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )

    def average_rating_display(self, obj):
        """Display average rating with stars."""
        if obj.average_rating == 0:
            return "-"
        stars = "★" * int(obj.average_rating) + "☆" * (5 - int(obj.average_rating))
        return f"{obj.average_rating:.1f} {stars}"
    average_rating_display.short_description = "Rating"

    def image_preview(self, obj):
        """Show small thumbnail in admin list."""
        if obj.image:
            return format_html(
                '<img src="{}" style="max-height: 60px;"/>',
                obj.image.url
            )
        return "-"
    image_preview.short_description = "Image"

    def get_readonly_fields(self, request, obj=None):
        """Make chat_history read-only if object exists (to avoid accidental edits)."""
        if obj:
            return self.readonly_fields + ('chat_history',)
        return self.readonly_fields


@admin.register(Rating)
class RatingAdmin(admin.ModelAdmin):
    """
    Admin interface for Rating model.
    """
    list_display = ('user', 'recipe_link', 'stars', 'created_at')
    list_filter = ('stars', 'created_at')
    search_fields = ('user__email', 'user__username', 'recipe__title')
    list_per_page = 50
    readonly_fields = ('created_at',)
    ordering = ('-created_at',)
    date_hierarchy = 'created_at'

    fieldsets = (
        (None, {
            'fields': ('user', 'recipe', 'stars')
        }),
        ('Metadata', {
            'fields': ('created_at',),
            'classes': ('collapse',)
        }),
    )

    def recipe_link(self, obj):
        """Link to the recipe in admin."""
        url = f"/admin/chef_api/recipe/{obj.recipe.id}/change/"
        return format_html('<a href="{}">{}</a>', url, obj.recipe.title)
    recipe_link.short_description = "Recipe"

    def has_add_permission(self, request):
        """Prevent manual creation of ratings via admin (should be done via API)."""
        return False  # Optional: disable adding ratings directly in admin