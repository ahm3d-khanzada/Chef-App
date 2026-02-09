# chef_api/setup_langgraph.py
"""
Run this script once to setup LangGraph PostgreSQL tables:
python manage.py shell < chef_api/setup_langgraph.py

Or from Django shell:
>>> from chef_api.setup_langgraph import setup_tables
>>> setup_tables()
"""

def setup_tables():
    """Initialize LangGraph PostgreSQL tables"""
    print("🔧 Setting up LangGraph PostgreSQL tables...")
    
    from django.conf import settings
    from langgraph.checkpoint.postgres import PostgresSaver
    from langgraph.store.postgres import PostgresStore
    
    # Build connection string
    conn_string = (
        f"postgresql://{settings.DATABASES['default']['USER']}:{settings.DATABASES['default']['PASSWORD']}"
        f"@{settings.DATABASES['default']['HOST']}:{settings.DATABASES['default']['PORT']}/{settings.DATABASES['default']['NAME']}"
    )
    
    try:
        # Initialize checkpointer - FIXED: Properly enter context manager
        print("📦 Creating PostgresSaver...")
        checkpointer_cm = PostgresSaver.from_conn_string(conn_string)
        checkpointer = checkpointer_cm.__enter__()
        checkpointer.setup()
        print("✅ Checkpointer tables created successfully")
        
        # Initialize store - FIXED: Properly enter context manager
        print("📦 Creating PostgresStore...")
        ltm_store_cm = PostgresStore.from_conn_string(conn_string)
        ltm_store = ltm_store_cm.__enter__()
        ltm_store.setup()
        print("✅ Long-term memory store tables created successfully")
        
        print("\n🎉 All LangGraph tables initialized successfully!")
        print("\nCreated tables:")
        print("  - checkpoints (for conversation state)")
        print("  - checkpoint_writes (for state updates)")
        print("  - store (for long-term user profiles)")
        
        return True
        
    except Exception as e:
        print(f"\n❌ Error setting up tables: {e}")
        print("\nThis might be normal if tables already exist.")
        print("You can safely ignore this if migrations have run before.")
        return False


if __name__ == "__main__":
    import os
    import django
    
    # Setup Django
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'chef.settings')
    django.setup()
    
    # Run setup
    setup_tables()