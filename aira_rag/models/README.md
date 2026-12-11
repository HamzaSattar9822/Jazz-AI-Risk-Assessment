# Local embedding model

Copy the sentence-transformers folder of the embedding model here (the same one your original RAG used):

    models/bge-small-en-v1.5/      (config.json, model.safetensors, tokenizer files, modules.json, ...)

It is loaded with `local_files_only=True`; nothing is ever downloaded. The shipped index
(`knowledge_base/aira_index.sqlite3`) was built with `bge-small-en-v1.5` (384-d). If you use a different model,
point `RAG_EMBED_MODEL_DIR` at it and rebuild the index (`python -m aira_rag.build_index`).

The generation model (Qwen) is no longer local: answers come from the corporate LLM gateway (see `.env.example`).
