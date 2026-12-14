from anthropic import  Anthropic
from openai import OpenAI


def openaiStreamer(llm, prompt_data):
    """
    Générateur SSE pour openai:
    - appelle le llm en streaming
    - récupère et yield chaque token
    """
    client = OpenAI(api_key=llm.api_key)
    
    kwargs: dict = {
        "model": llm.model_id or "gpt-4o-mini",
        "messages": [
            {
                "role": "system", 
                "content": prompt_data.system_text
            }, 
            *prompt_data.build_messages()],
        "stream": True
    }
    if llm.temperature is not None:
        kwargs["temperature"] = llm.temperature
        
    response = client.chat.completions.create(**kwargs)
    for chunk in response:
        delta = chunk.choices[0].delta.content if chunk.choices else None
        if delta:
            yield delta
        
        
def anthropicStreamer(llm, prompt_data):
    """
    Générateur SSE pour anthropic:
    - appelle le llm en streaming
    - récupère et yield chaque token
    """
    client = Anthropic(api_key=llm.api_key)
    
    kwargs: dict = {
        "model": llm.model_id or "claude-haiku-5-5",
        "max_tokens": llm.max_tokens or 2048,
        "messages": prompt_data.build_messages(),
    }
    
    if llm.temperature is not None:
        kwargs["temperature"] = llm.temperature
    if prompt_data.system_text:
        kwargs["system"] = prompt_data.system_text

    with client.messages.stream(**kwargs) as stream:
        for text in stream.text_stream:
            if text:
                yield text


TOKEN_STREAMERS = {
    "openai": openaiStreamer,
    "anthropic": anthropicStreamer,
    # ajouter ici les autres providers
}
