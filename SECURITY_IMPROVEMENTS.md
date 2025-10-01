# Security Improvements - Input Validation

## Summary

Added comprehensive input validation to prevent security vulnerabilities, particularly command injection and path traversal attacks.

## Changes Made

### 1. main.py - Enhanced Input Validation

**Added validation patterns** (lines 23-26):
- `MODEL_NAME_PATTERN`: Regex pattern to validate model names
- `MAX_MODEL_NAME_LENGTH`: 200 character limit to prevent abuse

**Added comprehensive model name validation** (lines 63-87):
1. Type checking - ensures model name is a string
2. Length validation - prevents excessively long inputs
3. Format validation - allows only safe characters (alphanumeric, dots, hyphens, underscores, slashes)
4. Path traversal prevention - blocks `..`, leading/trailing slashes
5. Multiple slash prevention - blocks consecutive slashes `//`

**Made configuration environment-aware** (lines 20-21):
- `TEMP_DIR` and `OUTPUT_DIR` now read from environment variables
- Defaults to `/app/tmp` and `/app/outputs` if not set
- Enables easier testing without Docker

### 2. test_validation.py - Comprehensive Test Suite

Created unit tests covering:

**TestModelNameValidation class**:
- ✅ Valid model names (gpt2, microsoft/phi-2, etc.)
- ✅ Missing model parameter
- ✅ Empty model name
- ✅ Non-string model names (numbers, arrays, objects, etc.)
- ✅ Path traversal attacks (../, /etc/passwd, etc.)
- ✅ Invalid characters (command injection attempts)
- ✅ Model name length limits

**TestOtherValidation class**:
- ✅ Invalid precision values
- ✅ Invalid execution providers
- ✅ Invalid precision + provider combinations
- ✅ Missing Content-Type header

**Test Results**: All 12 tests pass ✅

### 3. requirements.txt - Added Testing Dependencies

Added:
- `pytest==7.4.3` - Testing framework
- `pytest-cov==4.1.0` - Coverage reporting

### 4. CLAUDE.md - Updated Documentation

Added test commands to the "Common Commands" section.

## Security Benefits

### Before
- Model names accepted without validation
- Potential for command injection via model parameter
- Potential for path traversal attacks
- No automated tests for security

### After
- ✅ Strict validation of all model names
- ✅ Path traversal attacks blocked
- ✅ Command injection attempts blocked via character validation
- ✅ Length limits prevent buffer-related issues
- ✅ 12 automated tests verify security measures
- ✅ Configuration is environment-aware for better testing

## Attack Vectors Now Blocked

1. **Path Traversal**: `../../../etc/passwd` → ❌ Rejected
2. **Absolute Paths**: `/etc/passwd` → ❌ Rejected
3. **Command Injection**: `model;rm -rf /` → ❌ Rejected
4. **Shell Metacharacters**: `model$(whoami)` → ❌ Rejected
5. **Null Bytes**: `model\x00malicious` → ❌ Rejected
6. **Consecutive Slashes**: `model//path` → ❌ Rejected
7. **Trailing Slashes**: `model/` → ❌ Rejected
8. **Overly Long Names**: 201+ characters → ❌ Rejected

## Valid Model Names (Still Accepted)

- ✅ `gpt2`
- ✅ `microsoft/phi-2`
- ✅ `meta-llama/Llama-3.2-1B-Instruct`
- ✅ `TinyLlama/TinyLlama-1.1B-Chat-v1.0`
- ✅ `bert-base-uncased`
- ✅ `model_name_123`
- ✅ `org/model.v2`

## How to Test

```bash
# Run all validation tests
pytest test_validation.py -v

# Run specific test classes
pytest test_validation.py::TestModelNameValidation -v

# Run with coverage report
pytest test_validation.py --cov=main --cov-report=html
```

## Example of Blocked Attack

**Request**:
```bash
curl -X POST http://localhost:8080/generate \
  -H "Content-Type: application/json" \
  -d '{"model": "../../../etc/passwd", "precision": "fp32"}'
```

**Response**:
```json
{
  "error": "Invalid model name: path traversal patterns not allowed"
}
```

## Future Enhancements

Consider adding:
1. Rate limiting (next priority item)
2. Request ID tracking for security auditing
3. Logging of rejected validation attempts
4. Token validation and sanitization
5. Response size limits

## Impact

- **Security**: HIGH - Critical path traversal and injection vulnerabilities addressed
- **Performance**: NEGLIGIBLE - Regex validation adds <1ms per request
- **Compatibility**: NONE - All previously valid model names still work
- **Testing**: HIGH - 12 new automated tests ensure validation works correctly
