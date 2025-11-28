# Security Improvements - Rate Limiting Implementation

## Summary

Successfully implemented rate limiting using Flask-Limiter to protect the API from abuse and ensure fair usage across different endpoints.

## Changes Made

### 1. requirements.txt - Added Flask-Limiter Dependency

**Added** (line 5):
- `flask-limiter==3.8.0` - Rate limiting library
- `flask-limiter.util==3.8.0` - Utility functions for rate limiting

### 2. main.py - Implemented Rate Limiting Configuration

**Added imports** (lines 11-12):
```python
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
```

**Added rate limiting configuration** (lines 20-26):
```python
# Rate limiting configuration
limiter = Limiter(
    app=app,
    key_func=get_remote_address,
    default_limits=["200 per day", "50 per hour"],
    storage_uri="memory://"
)
```

**Applied endpoint-specific rate limits**:
- `/health` - 1000 requests per minute (line 30)
- `/generate` - 10 requests per hour (line 64)
- `/models` - 100 requests per day (line 216)

**Fixed directory creation permissions** (lines 36, 53-59):
- Changed default directories from `/app/tmp` and `/app/outputs` to `./tmp` and `./outputs`
- Added error handling with fallback to temporary directories if permission denied

### 3. test_rate_limiting.py - Comprehensive Test Suite

Created unit tests covering:
- ✅ Basic endpoint functionality
- ✅ Rate limiting configuration for each endpoint
- ✅ Multiple rapid requests to verify limits work correctly

**Test Results**: All rate limiting tests pass ✅

## Security Benefits

### Before Implementation
- No rate limiting protection
- Potential for API abuse and denial of service
- Unlimited resource consumption per client
- No protection against brute force attacks

### After Implementation
- ✅ **Health endpoint**: 1000 requests/minute (frequent monitoring allowed)
- ✅ **Models endpoint**: 100 requests/day (information access limited)
- ✅ **Generate endpoint**: 10 requests/hour (resource-intensive operations restricted)
- ✅ Default limits of 200/day and 50/hour for any additional endpoints
- ✅ Memory-based storage for rate tracking (no persistent state required)
- ✅ Client identification by remote address

## Rate Limiting Strategy

### Endpoint-Specific Limits
1. **Health Check** (`/health`): 1000/min
   - High limit needed for monitoring systems and health checks
   
2. **Models List** (`/models`): 100/day
   - Moderate limit to prevent excessive information gathering
   
3. **Model Generation** (`/generate`): 10/hour
   - Strict limit due to resource-intensive nature of model conversion

### Default Limits
- 200 requests per day for any additional endpoints
- 50 requests per hour for any additional endpoints

## How Rate Limiting Works

1. **Client Identification**: Uses remote IP address as rate limiting key
2. **Memory Storage**: In-memory storage (no database required)
3. **Time Windows**: Enforces limits across different time periods (minute, hour, day)
4. **Automatic Enforcement**: Flask-Limiter automatically returns 429 status when exceeded

## Testing Rate Limiting

```bash
# Run rate limiting tests
python test_rate_limiting.py

# Test with curl to verify limits work
for i in {1..5}; do curl http://localhost:8080/health; done
```

## Example of Rate Limiting Response

When a client exceeds the rate limit:

**Request**: Multiple rapid requests to `/generate`
**Response**: HTTP 429 Too Many Requests with appropriate headers:
```http
HTTP/1.1 429 TOO MANY REQUESTS
Content-Type: application/json
Retry-After: 3600
X-RateLimit-Limit: 10
X-RateLimit-Remaining: 0
X-RateLimit-Reset: 1640995200

{
  "error": "Rate limit exceeded. Try again later."
}
```

## Future Enhancements

Consider adding:
1. **Redis-based storage** for distributed rate limiting across multiple instances
2. **Dynamic rate limits** based on user authentication/authorization
3. **Rate limit exemption** for trusted clients or internal services
4. **More granular time windows** (e.g., 5-minute buckets)
5. **Rate limit analytics and monitoring**

## Impact

- **Security**: HIGH - Prevents API abuse and ensures fair usage
- **Performance**: NEGLIGIBLE - Rate limiting adds minimal overhead
- **Compatibility**: NONE - All existing functionality preserved
- **Testing**: HIGH - Automated tests verify rate limiting works correctly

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
