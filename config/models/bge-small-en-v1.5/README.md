# BAAI/bge-small-en-v1.5 tokenizer (pinned)

`tokenizer.json` is the unmodified file from https://huggingface.co/BAAI/bge-small-en-v1.5
(`resolve/main/tokenizer.json`), downloaded 2026-11-27. It is byte-identical to the file at the immutable revision
`5c38ec7c405ec4b44b94cc5a9bb96e735b38267a` (verified 2026-11-29; the file is unchanged since at least revision
`b49342cb`), so the tokenizer id recorded on plans and manifests is
`BAAI/bge-small-en-v1.5@5c38ec7c405ec4b44b94cc5a9bb96e735b38267a#<sha256>` (`cii.platform.models.tokenizer.KNOWN_REVISIONS`). The model and its tokenizer are released by BAAI
under the MIT licence.

The D06 dense-unit planner (`cii/ingestion/dense_units.py`) counts model tokens with it offline
(`cii/platform/models/tokenizer.py`); nothing is downloaded at run time. Configure:

    CII_BGE_TOKENIZER_PATH=config/models/bge-small-en-v1.5/tokenizer.json   # /srv/cii/... in the image
    CII_BGE_TOKENIZER_SHA256=d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66

The loader refuses a file whose SHA-256 differs. Replacing the file changes the tokenizer id recorded on
dense-unit plans and index manifests and therefore needs a new index generation.
