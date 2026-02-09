from rest_framework import serializers
from .models import Recipe, Rating
from django.core.validators import MinValueValidator, MaxValueValidator

class RecipeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Recipe
        fields = '__all__'
        read_only_fields = ('user', 'summary', 'chat_history', 'average_rating', 'rating_count', 'created_at', 'updated_at')

    def validate_title(self, value):
        if len(value) < 5:
            raise serializers.ValidationError("Title must be at least 5 characters.")
        return value

    def validate_image(self, value):
        if value and value.size > 2 * 1024 * 1024:  # 2MB limit
            raise serializers.ValidationError("Image too large (max 2MB).")
        return value

class RatingSerializer(serializers.ModelSerializer):
    stars = serializers.IntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])

    class Meta:
        model = Rating
        fields = ['id', 'stars', 'created_at']