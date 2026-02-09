from django.core.management.base import BaseCommand
from chef_api.rag_utils import rag_instance
from langchain_community.document_loaders import TextLoader
import os

class Command(BaseCommand):
    help = "Load sample cooking knowledge into RAG (PDFs, text, etc.)"

    def handle(self, *args, **options):
        # Example 1: Ingest sample text
        sample_text = """
        Perfect Pasta: Boil 4L water with 1 tbsp salt. Add 400g pasta. Cook al dente 8-10 min for spaghetti.
        Check doneness by tasting. Reserve 1 cup pasta water before draining. Never rinse pasta.
        """
        count = rag_instance.ingest_text(sample_text, source_type="sample")
        self.stdout.write(self.style.SUCCESS(f"Ingested {count} text chunks"))

        # Example 2: If you have a PDF in media/cooking_guides/
        pdf_path = "media\cooking_guides\910183343-PAKISTANI-RECIPES-BOOK.pdf"  # put a real PDF here or skip
        if os.path.exists(pdf_path):
            count = rag_instance.ingest_pdf(pdf_path, metadata={"topic": "basics"})
            self.stdout.write(self.style.SUCCESS(f"Ingested PDF: {count} chunks"))

        self.stdout.write(self.style.SUCCESS("RAG data loaded successfully"))