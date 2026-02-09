import os
from typing import List, Dict, Any, Optional
from pathlib import Path

from langchain_openai import OpenAIEmbeddings
from langchain_community.vectorstores import FAISS
from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document
from django.conf import settings
import hashlib
import json
from dotenv import load_dotenv

load_dotenv()


class ChefRAG:
    """
    RAG (Retrieval Augmented Generation) system for cooking knowledge.
    
    Manages:
    - Vector embeddings of cooking content
    - PDF ingestion
    - Chat history storage
    - Similarity search with filters
    """
    
    def __init__(self):
        self.embeddings = OpenAIEmbeddings(
            model=os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-large")
        )
        self.index_path = Path(settings.BASE_DIR) / os.getenv("RAG_INDEX_PATH", "faiss_index_cooking")
        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=1000,
            chunk_overlap=200,
            length_function=len,
            is_separator_regex=False,
        )
        self.vectorstore: Optional[FAISS] = None
        self._load_or_create_index()

    def _load_or_create_index(self):
        """Load existing FAISS index or create new one."""
        if self.index_path.exists():
            try:
                self.vectorstore = FAISS.load_local(
                    str(self.index_path),
                    self.embeddings,
                    allow_dangerous_deserialization=True
                )
                print(f"✅ Loaded existing FAISS index from {self.index_path}")
            except Exception as e:
                print(f"⚠️ Failed to load index, creating new: {e}")
                self.vectorstore = FAISS.from_texts(
                    ["Initial cooking knowledge base"], 
                    self.embeddings
                )
                self._save_index()
        else:
            print(f"📝 Creating new FAISS index at {self.index_path}")
            self.index_path.parent.mkdir(parents=True, exist_ok=True)
            self.vectorstore = FAISS.from_texts(
                ["Initial cooking knowledge base"], 
                self.embeddings
            )
            self._save_index()

    def _save_index(self):
        """Persist FAISS index to disk."""
        try:
            self.index_path.parent.mkdir(parents=True, exist_ok=True)
            self.vectorstore.save_local(str(self.index_path))
            print(f"💾 FAISS index saved to {self.index_path}")
        except Exception as e:
            print(f"❌ Failed to save FAISS index: {e}")

    def _create_document(
        self, 
        content: str, 
        source_type: str, 
        metadata: Dict[str, Any]
    ) -> Document:
        """
        Create a LangChain Document with rich metadata.
        
        Args:
            content: Text content to store
            source_type: Type of source (pdf, chat, text, recipe)
            metadata: Additional metadata to attach
            
        Returns:
            Document object with content and metadata
        """
        doc_id = hashlib.sha256(
            (content + json.dumps(metadata, sort_keys=True)).encode()
        ).hexdigest()[:16]
        
        metadata.update({
            "source_type": source_type,
            "doc_id": doc_id,
            "user_id": metadata.get("user_id"),
            "thread_id": metadata.get("thread_id"),
            "timestamp": metadata.get("timestamp"),
        })
        
        return Document(page_content=content.strip(), metadata=metadata)

    def ingest_pdf(self, pdf_path: str, metadata: Dict[str, Any] = None) -> int:
        """
        Ingest a PDF file into the RAG system.
        
        Args:
            pdf_path: Path to PDF file (local or uploaded)
            metadata: Optional metadata to attach to chunks
            
        Returns:
            Number of chunks added
        """
        if metadata is None:
            metadata = {}
            
        try:
            loader = PyPDFLoader(pdf_path)
            pages = loader.load()
            chunks = self.text_splitter.split_documents(pages)
            
            docs = [
                self._create_document(
                    chunk.page_content, 
                    "pdf", 
                    {**metadata, **chunk.metadata}
                ) 
                for chunk in chunks
            ]
            
            self.vectorstore.add_documents(docs)
            self._save_index()
            
            print(f"✅ Ingested PDF: {pdf_path} ({len(docs)} chunks)")
            return len(docs)
            
        except Exception as e:
            print(f"❌ PDF ingestion failed: {e}")
            return 0

    def ingest_text(
        self, 
        text: str, 
        source_type: str = "text", 
        metadata: Dict = None
    ) -> int:
        """
        Ingest raw text content.
        
        Args:
            text: Raw text to ingest
            source_type: Type of content (text, chat, recipe)
            metadata: Optional metadata
            
        Returns:
            Number of chunks added
        """
        if metadata is None:
            metadata = {}
            
        if not text or not text.strip():
            print("⚠️ Empty text provided, skipping ingestion")
            return 0
            
        try:
            chunks = self.text_splitter.split_text(text)
            docs = [
                self._create_document(chunk, source_type, metadata) 
                for chunk in chunks
            ]
            
            self.vectorstore.add_documents(docs)
            self._save_index()
            
            print(f"✅ Ingested text: {len(docs)} chunks (type: {source_type})")
            return len(docs)
            
        except Exception as e:
            print(f"❌ Text ingestion failed: {e}")
            return 0

    def ingest_chat_history(
        self, 
        messages: List[Dict], 
        user_id: Any, 
        thread_id: str
    ) -> int:
        """
        Ingest chat history from raw message dictionaries.
        
        Args:
            messages: List of message dicts with 'role' and 'content' keys
            user_id: User ID for filtering
            thread_id: Thread ID for filtering
            
        Returns:
            Number of chunks added
        """
        if not messages:
            print("⚠️ Empty message list, skipping ingestion")
            return 0
        
        try:
            combined_text = ""
            for msg in messages:
                role = msg.get("role", "unknown")
                content = msg.get("content", "")
                combined_text += f"{role.upper()}: {content}\n\n"
            
            metadata = {
                "user_id": user_id,
                "thread_id": thread_id,
                "message_count": len(messages)
            }
            
            return self.ingest_text(combined_text, source_type="chat", metadata=metadata)
            
        except Exception as e:
            print(f"❌ Chat history ingestion failed: {e}")
            return 0
    
    def ingest_chat_from_graph(
        self, 
        messages: List[dict], 
        user_id: int, 
        thread_id: str
    ) -> int:
        """
        Ingest chat history from LangGraph state.
        
        This is the primary method used by the Chef API to ingest conversations
        into the RAG system after recipes are created.
        
        Args:
            messages: List of message dicts with 'role' and 'content' keys
            user_id: User ID for filtering
            thread_id: Thread ID for filtering
            
        Returns:
            Number of chunks added
        """
        if not messages:
            print("⚠️ Empty message list, skipping ingestion")
            return 0
            
        try:
            # Build combined text from messages
            combined_text = "\n".join([
                f"{msg.get('role', 'unknown').upper()}: {msg.get('content', '')}" 
                for msg in messages
            ])
            
            metadata = {
                "user_id": user_id,
                "thread_id": thread_id,
                "message_count": len(messages)
            }
            
            return self.ingest_text(combined_text, source_type="chat", metadata=metadata)
            
        except Exception as e:
            print(f"❌ Graph chat ingestion failed: {e}")
            return 0

    def query(
        self, 
        question: str, 
        k: int = 6, 
        user_id: Any = None, 
        thread_id: str = None, 
        source_types: List[str] = None
    ) -> List[Dict]:
        """
        Query the RAG system with optional filters.
        
        Args:
            question: Search query
            k: Number of results to return
            user_id: Filter by user ID
            thread_id: Filter by thread ID
            source_types: Filter by source types (e.g., ['pdf', 'chat'])
            
        Returns:
            List of dicts with 'content', 'metadata', and 'score' keys
        """
        try:
            # Build filters
            filters = {}
            if user_id:
                filters["user_id"] = user_id
            if thread_id:
                filters["thread_id"] = thread_id
            if source_types:
                filters["source_type"] = {"$in": source_types}
            
            # Configure retriever
            if filters:
                retriever = self.vectorstore.as_retriever(
                    search_type="similarity_score_threshold",
                    search_kwargs={
                        "k": k, 
                        "score_threshold": 0.65, 
                        "filter": filters
                    }
                )
            else:
                retriever = self.vectorstore.as_retriever(
                    search_kwargs={"k": k}
                )
            
            # Execute search
            docs = retriever.invoke(question)
            
            # Format results
            results = [
                {
                    "content": doc.page_content,
                    "metadata": doc.metadata,
                    "score": getattr(doc, "score", None)
                }
                for doc in docs
            ]
            
            print(f"🔍 RAG query: '{question[:50]}...' → {len(results)} results")
            return results
            
        except Exception as e:
            print(f"❌ RAG query failed: {e}")
            return []


# Singleton instance - used throughout the application
rag_instance = ChefRAG()