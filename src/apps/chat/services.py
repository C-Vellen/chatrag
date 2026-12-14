import json
import logging
from dataclasses import dataclass
from collections.abc import Iterator
from retrieval.retriever import retrieve_chunks
from chat.models import SystemPrompt, Conversation, Message, LLMModel
from chat.llm import TOKEN_STREAMERS


logger = logging.getLogger(__name__)


@dataclass
class PromptData():
    """Format d'échange des données envoyées au llm"""
    system: dict[str, str]    # prompt system
    historic: list[dict[str, str]]   # historique des messages
    query: dict[str, str]      # dernier message
        
    def build_messages(self) -> list[dict[str, str]]:
        return [*self.historic, self.query]

    @property
    def system_text(self) -> str:
        return self.system.get("content", "")
    
    

def build_context(question: str) -> tuple[str, list]:
    """Récupère les chunks pertinents et construit le contexte."""
    results = retrieve_chunks(question)

    context_parts = []
    chunks_meta   = []

    for r in results:
        title = r.chunk.metadata.get("title", "?")
        context_parts.append(
            f"[Source: {title} | similarité: {r.similarity}]\n"
            f"{r.chunk.page_content}"
        )
        chunk_meta = r.chunk.metadata
        chunk_meta.update({
            "similarity"    : r.similarity,
            "distance"      : r.distance,
        })
        chunks_meta.append(chunk_meta)
        logger.info(f"chunks_list: {"\n\n---\n\n".join(context_parts)}")
        
    return "\n\n---\n\n".join(context_parts), chunks_meta


def build_prompt_system() -> dict[str, str]:
    """Construit le prompt system"""
    system_prompt = SystemPrompt.get_active()
    return {
        "role": "system", 
        "content": system_prompt.prompt
        }


def build_historic(conversation: Conversation) -> list[dict[str, str]]:
    """Construit l'historique des messages"""
    return [{
        "role": msg.role, 
        "content": msg.content
        } for msg in conversation.messages.all()]


def build_query(question: str, context: str) -> dict[str, str]:
    """Construit le dernier message avec la question et le contexte rag."""
    user_content = f"""Contexte :\n{context}\n\nQuestion : {question}"""
    return {
        "role": "user", 
        "content": user_content
        }
    

def stream_response(conversation:Conversation, question:str) -> Iterator[str]:
    """
    Générateur SSE :
    - appelle le llm en streaming
    - récupère et yield chaque token
    - sauvegarde le message en base et met à jour la conversation à la fin
    """
    
    llm = LLMModel.get_active_model()
    token_streamer = llm.get_token_streamer()
    full_response = ""
    completed = False
    
    # Retrieval
    context, chunks_meta = build_context(question)
    
    # Sauvegarde du message utilisateur
    Message.objects.create(
        conversation = conversation,
        role         = "user",
        content      = question,
    )

    # Construction du prompt à envoyer au llm
    prompt_data = PromptData(
        system=build_prompt_system(),
        historic=build_historic(conversation),
        query=build_query(question, context)        
    )
    
    # Appel au llm en SSE
    try:
        for token in token_streamer(llm, prompt_data):
            full_response += token
            yield f"data: {json.dumps({'type': 'token', 'value': token})}\n\n"
        completed = True
    # Sauvegarde de la réponse complète en base
    finally:
        if completed and full_response:
            Message.objects.create(
                conversation=conversation,
                role="assistant",
                content=full_response,
                chunks_used=chunks_meta,
            )
            yield f"data: {json.dumps({'type': 'done'})}\n\n"


def generate_title(question: str) -> str:
    """génère un titre court."""
    return question[:60]
