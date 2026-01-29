from django.contrib import admin
from .models import User

@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ('email', 'username', 'full_name', 'city', 'role', 'is_staff', 'date_joined')
    search_fields = ('email', 'username', 'full_name', 'phone_number')
    list_filter = ('role', 'is_staff', 'is_active')
    ordering = ('-date_joined',)