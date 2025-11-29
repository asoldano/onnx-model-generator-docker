# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

This is a Dockerized REST API service that converts HuggingFace models to ONNX format using `onnxruntime-genai`. The service accepts HTTP requests and returns optimized ONNX models as downloadable zip files.

## Core Architecture

**Single-file Flask application** (`main.py`):
- Flask REST API with 3 endpoints: `/health`, `/models`, `/generate`
- Spawns `onnxruntime_genai.models.builder` subprocess for model conversion
- Creates temporary directories for each conversion request, returns zip archive
- Uses environment variables (`HF_TOKEN`, `HUGGING_FACE_HUB_TOKEN`) for HuggingFace authentication
- Model generation happens in temp directory, gets archived, then temp directory is auto-deleted

**Valid precision + execution_provider combinations**:
- Defined in `VALID_COMBINATIONS` in main.py:23-28
- Example: `(precision='int4', execution_provider='cpu')` or `(precision='fp16', execution_provider='cuda')`
- Invalid combinations return HTTP 400 error

**Security model**:
- Container runs as non-root user `appuser`
- HuggingFace tokens passed via API request parameters (NOT baked into image)
- Tokens set as environment variables for subprocess, never passed as CLI args

## Common Commands

### Run Tests
```bash
# Run validation tests
pytest test_validation.py -v

# Run rate limiting tests
pytest test_rate_limiting.py -v

# Run all tests with coverage
pytest test_validation.py test_rate_limiting.py --cov=main --cov-report=term
```

### Build Docker image
```bash
docker build -t onnx-model-generator-service:latest .
```

### Run container
```bash
docker run -d --name onnx-generator -p 8080:8080 onnx-model-generator-service:latest
```

### Test with curl (recommended test method)
```bash
# Health check
curl http://127.0.0.1:8080/health

# Generate model (int4 recommended for speed/size)
TOKEN=$(cat myhftoken) && curl -X POST http://127.0.0.1:8080/generate \
  -H "Content-Type: application/json" \
  -d "{\"model\": \"TinyLlama/TinyLlama-1.1B-Chat-v1.0\", \"precision\": \"int4\", \"execution_provider\": \"cpu\", \"token\": \"$TOKEN\"}" \
  -o tinyllama_int4_model.zip
```

### Run Python test suite
```bash
python test_container.py
```

### Container debugging
```bash
# View logs
docker logs onnx-generator

# Access shell
docker exec -it onnx-generator /bin/bash

# Stop/remove
docker stop onnx-generator && docker rm onnx-generator
```

## Key Technical Details

**Dependencies** (requirements.txt):
- Flask 3.1.0 + Gunicorn 23.0.0 (web server)
- onnxruntime-genai 0.8.2 (model conversion tool)
- torch 2.5.1, transformers 4.52.4 (ML framework)

**Dockerfile**:
- Multi-stage build (builder + final)
- Final image: `python:3.13-slim`
- Gunicorn with 2 workers, 300s timeout
- HuggingFace cache: `/app/cache`

**File paths**:
- Temp dir: `/app/tmp`
- Output dir: `/app/outputs`
- Working dir: `/app`

## Common Issues

**Worker crashes/OOM**: Use `int4` precision instead of `fp32` (reduces memory ~4x, ~636MB vs ~2.5GB for TinyLlama)

**Model generation timeout**: Default subprocess timeout is 1800s (30 min). Large models with fp32 may need more time or should use int4.

**Connection refused with localhost**: If using podman, use `127.0.0.1:8080` instead of `localhost:8080`

**Invalid precision/provider combo**: Check `VALID_COMBINATIONS` in main.py:23-28. Not all combinations are supported by onnxruntime-genai.

## Rate Limiting

**Implementation**: Uses Flask-Limiter with hybrid IP/token-based rate limiting
- IP-based limits for unauthenticated requests
- Token-based limits (higher) for authenticated requests
- Different limits per endpoint based on resource intensity

**Default limits**:
- `/generate`: 5/hour (unauth), 20/hour (auth)
- `/models`: 30/minute
- `/health`: 60/minute

**Environment variables**:
- `RATELIMIT_ENABLED`: Enable/disable rate limiting
- `RATELIMIT_STORAGE_URL`: Storage backend (memory:// or redis://)
- `RATELIMIT_GENERATE_UNAUTH`: Generate endpoint unauthenticated limit
- `RATELIMIT_GENERATE_AUTH`: Generate endpoint authenticated limit
- `RATELIMIT_MODELS`: Models endpoint limit
- `RATELIMIT_HEALTH`: Health endpoint limit

**Testing rate limiting**:
```bash
# Test unauthenticated rate limiting
for i in {1..6}; do curl -X POST http://localhost:8080/generate \
  -H "Content-Type: application/json" \
  -d '{"model": "gpt2", "precision": "fp32"}'; done

# Test authenticated rate limiting (higher limits)
TOKEN=$(cat myhftoken)
for i in {1..21}; do curl -X POST http://localhost:8080/generate \
  -H "Content-Type: application/json" \
  -d "{\"model\": \"gpt2\", \"precision\": \"fp32\", \"token\": \"$TOKEN\"}"; done
```
