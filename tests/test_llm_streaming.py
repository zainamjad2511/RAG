import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from openai.types.chat import ChatCompletion, ChatCompletionChunk
from openai.types.chat.chat_completion import Choice
from openai.types.chat.chat_completion_chunk import Choice as ChunkChoice
from openai.types.chat.chat_completion_chunk import ChoiceDelta
from openai.types.chat.chat_completion_message import ChatCompletionMessage

from app.providers.llm.openai_provider import OpenAIProvider
from app.providers.llm.qwen_ollama import QwenOllamaProvider


@pytest.mark.asyncio
async def test_openai_streaming():
    provider = OpenAIProvider(api_key="test-key")
    
    # Mock for complete()
    mock_complete_response = ChatCompletion(
        id="test-id",
        choices=[Choice(finish_reason="stop", index=0, message=ChatCompletionMessage(content="Hello world", role="assistant"))],
        created=123,
        model="gpt-4o-mini",
        object="chat.completion",
    )
    
    # Mock for stream()
    async def mock_stream_response():
        chunks = ["Hello", " ", "world"]
        for chunk in chunks:
            yield ChatCompletionChunk(
                id="test-id",
                choices=[ChunkChoice(delta=ChoiceDelta(content=chunk), finish_reason=None, index=0)],
                created=123,
                model="gpt-4o-mini",
                object="chat.completion.chunk",
            )
    
    with patch.object(provider._client.chat.completions, "create", new_callable=AsyncMock) as mock_create:
        mock_create.return_value = mock_complete_response
        complete_text = await provider.complete("Say hello")
        assert complete_text == "Hello world"
        
        # Test stream
        mock_create.return_value = mock_stream_response()
        streamed_text = ""
        async for chunk in provider.stream("Say hello"):
            streamed_text += chunk
        
        assert streamed_text == "Hello world"
        assert complete_text == streamed_text


@pytest.mark.asyncio
async def test_qwen_ollama_streaming():
    provider = QwenOllamaProvider()
    
    # Mock for complete()
    mock_post_response = MagicMock()
    mock_post_response.raise_for_status = MagicMock()
    mock_post_response.json.return_value = {"message": {"content": "Hello world"}}
    
    # Mock for stream()
    mock_stream_response = AsyncMock()
    mock_stream_response.raise_for_status = MagicMock()
    
    async def mock_aiter_lines():
        chunks = ["Hello", " ", "world"]
        for chunk in chunks:
            yield json.dumps({"message": {"content": chunk}})
            yield "" # Simulate blank line which should be ignored
            
    mock_stream_response.aiter_lines = mock_aiter_lines
    
    # Mock the context manager for stream
    mock_stream_context = AsyncMock()
    mock_stream_context.__aenter__.return_value = mock_stream_response
    
    with patch("httpx.AsyncClient") as MockClient:
        mock_client_instance = MockClient.return_value.__aenter__.return_value
        mock_client_instance.post = AsyncMock(return_value=mock_post_response)
        
        complete_text = await provider.complete("Say hello")
        assert complete_text == "Hello world"
        
        mock_client_instance.stream = MagicMock(return_value=mock_stream_context)
        
        streamed_text = ""
        async for chunk in provider.stream("Say hello"):
            streamed_text += chunk
            
        assert streamed_text == "Hello world"
        assert complete_text == streamed_text
