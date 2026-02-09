from django.test import TestCase

# Create your tests here.
import os
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "chef.settings")
import django
django.setup()

from chef_api.rag_utils import rag_instance

result = rag_instance.query("How to cook perfect biryani?", k=4)
for i, doc in enumerate(result):
    print(f"\n--- Result {i+1} (score: {doc['score']}) ---")
    print(doc["content"][:300])
    print("Metadata:", doc["metadata"])