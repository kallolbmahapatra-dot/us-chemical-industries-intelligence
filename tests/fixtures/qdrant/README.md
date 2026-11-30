# Synthetic Qdrant 1.20.x REST fixtures

**These files are synthetic.** They were written by hand to follow the structure of the Qdrant
1.20.x REST responses for `GET /` and `GET /collections/{collection_name}`, with the collection
configured exactly as `docs/infrastructure/qdrant-dev-collection-spec.v1.0.1.md` §2 and §5
require. They were **not** captured from the live `cii-dev-free` cluster, and no request was
sent to any Qdrant service to produce them.

Spec v1.0.1 §5 states that the exact response shape returned by the live Qdrant 1.20.2
collection-info endpoint must be captured in a synthetic test before the preflight is treated as
live-schema verified. Until the owner captures that read-back (a read-only `GET`, run locally
with the owner's credentials), these fixtures prove only that the validator accepts the
documented REST shapes, not that it matches the live cluster byte for byte.

| File | Shape |
|---|---|
| `synthetic_root_v1_20_2.json` | `GET /` server information, version 1.20.2 (the version observed in ADR-0004) |
| `synthetic_collection_cii_dev_v1_rest.json` | `GET /collections/cii_dev_v1`: named dense vector, `lexical_text` text index in the REST form (`params.type = "text"`), BM25 scoring, required keyword and datetime indexes; keyword indexes appear both without `params` and with typed `params` |
| `synthetic_collection_cii_dev_v1_tagged_text_params.json` | Same collection with the text-index parameters in the tagged form (`params.text = {...}`) already tolerated by the PR #4 preflight |

Negative cases are derived in the tests by copying a valid fixture and changing one field.
No credentials, hostnames of real clusters or SEC data appear in these files.
