from django.db import models
from django.contrib.auth import get_user_model
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db.models.signals import post_save
from django.dispatch import receiver

User = get_user_model()

class Recipe(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='recipes')
    title = models.CharField(max_length=200)
    summary = models.TextField()  # AI-summarized (ingredients, steps)
    chat_history = models.JSONField(default=list)  # Full history for resume/RAG
    image = models.ImageField(upload_to='recipes/', blank=True, null=True)
    diet_type = models.CharField(max_length=20, choices=User.DIET_CHOICES, blank=True)
    average_rating = models.FloatField(default=0.0)
    rating_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.title

    class Meta:
        ordering = ['-created_at']

class Rating(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    recipe = models.ForeignKey(Recipe, on_delete=models.CASCADE, related_name='ratings')
    stars = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'recipe')

# Signal to update average (efficient)
@receiver(post_save, sender=Rating)
def update_recipe_rating(sender, instance, **kwargs):
    recipe = instance.recipe
    ratings = recipe.ratings.all()
    if ratings:
        recipe.average_rating = sum(r.stars for r in ratings) / len(ratings)
        recipe.rating_count = len(ratings)
    else:
        recipe.average_rating = 0.0
        recipe.rating_count = 0
    recipe.save(update_fields=['average_rating', 'rating_count'])