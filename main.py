import os
import re
import logging
import tempfile
import shutil
import subprocess
import time
from collections import defaultdict, deque
from pathlib import Path
from flask import Flask, request, send_file, jsonify

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)

# Configuration
SUPPORTED_PRECISIONS = ['fp16', 'fp32', 'int4', 'int8']
SUPPORTED_EXECUTION_PROVIDERS = ['cpu', 'cuda', 'rocm', 'dml', 'webgpu', 'NvTensorRtRtx']
MAX_MODEL_SIZE = 50 * 1024 * 1024 * 1024  # 50GB limit
TEMP_DIR = os.environ.get('TEMP_DIR', '/app/tmp')
OUTPUT_DIR = os.environ.get('OUTPUT_DIR', '/app/outputs')

# Rate limiting configuration
RATE_LIMIT_ENABLED = os.environ.get('RATE_LIMIT_ENABLED', 'true').lower() == 'true'
RATE_LIMIT_GENERATE = int(os.environ.get('RATE_LIMIT_GENERATE', '5'))  # requests per minute
RATE_LIMIT_MODELS = int(os.environ.get('RATE_LIMIT_MODELS', '30'))  # requests per minute
RATE_LIMIT_WINDOW = int(os.environ.get('RATE_LIMIT_WINDOW', '60'))  # seconds

# In-memory rate limiting storage (IP -> deque of timestamps)
rate_limit_storage = defaultdict(deque)

# Model name validation pattern - allows alphanumeric, dots, hyphens, underscores, and forward slashes
# Supports formats like: "gpt2", "microsoft/phi-2", "meta-llama/Llama-3.2-1B-Instruct"
MODEL_NAME_PATTERN = re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9._/-]*[a-zA-Z0-9]$|^[a-zA-Z0-9]$')
MAX_MODEL_NAME_LENGTH = 200  # Reasonable limit to prevent abuse

# Valid precision + execution provider combinations (from error message)
VALID_COMBINATIONS = [
    ('fp32', 'cpu'), ('fp32', 'cuda'),
    ('fp16', 'cuda'), ('fp16', 'dml'), ('fp16', 'NvTensorRtRtx'),
    ('bf16', 'cuda'),
    ('int4', 'cpu'), ('int4', 'cuda'), ('int4', 'dml'), ('int4', 'webgpu')
]

# Ensure directories exist
os.makedirs(TEMP_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)

def get_client_ip():
    """Get the client IP address, handling proxies and load balancers"""
    # Check for forwarded IP addresses first (common in production deployments)
    if request.headers.get('X-Forwarded-For'):
        return request.headers.get('X-Forwarded-For').split(',')[0].strip()
    elif request.headers.get('X-Real-IP'):
        return request.headers.get('X-Real-IP')
    else:
        return request.remote_addr

def check_rate_limit(max_requests):
    """
    Check if the client has exceeded the rate limit.
    Returns tuple: (is_allowed, remaining_requests, reset_time)
    """
    if not RATE_LIMIT_ENABLED:
        return True, max_requests, int(time.time()) + RATE_LIMIT_WINDOW
    
    client_ip = get_client_ip()
    current_time = time.time()
    window_start = current_time - RATE_LIMIT_WINDOW
    
    # Get the request timestamps for this IP
    requests = rate_limit_storage[client_ip]
    
    # Remove old timestamps outside the window
    while requests and requests[0] < window_start:
        requests.popleft()
    
    # Check if the client has exceeded the limit
    if len(requests) >= max_requests:
        # Calculate when the oldest request will expire
        reset_time = int(requests[0] + RATE_LIMIT_WINDOW)
        return False, 0, reset_time
    
    # Add current request timestamp
    requests.append(current_time)
    
    # Calculate remaining requests
    remaining = max_requests - len(requests)
    reset_time = int(current_time + RATE_LIMIT_WINDOW)
    
    return True, remaining, reset_time

def add_rate_limit_headers(response, remaining, reset_time):
    """Add rate limit headers to the response"""
    response.headers['X-RateLimit-Limit'] = str(RATE_LIMIT_GENERATE if request.endpoint == 'generate_model' else RATE_LIMIT_MODELS)
    response.headers['X-RateLimit-Remaining'] = str(remaining)
    response.headers['X-RateLimit-Reset'] = str(reset_time)
    return response

@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint for container orchestration"""
    return jsonify({"status": "healthy", "service": "onnx-model-generator"}), 200

@app.route('/generate', methods=['POST'])
def generate_model():
    """Generate ONNX model from HuggingFace model"""
    try:
        # Check rate limit first
        is_allowed, remaining, reset_time = check_rate_limit(RATE_LIMIT_GENERATE)
        if not is_allowed:
            logger.warning(f"Rate limit exceeded for IP: {get_client_ip()}")
            response = jsonify({
                "error": "Rate limit exceeded",
                "message": f"Too many requests. Maximum {RATE_LIMIT_GENERATE} requests per {RATE_LIMIT_WINDOW} seconds.",
                "retry_after": reset_time - int(time.time())
            })
            response.status_code = 429
            return add_rate_limit_headers(response, 0, reset_time)
        
        # Validate request
        if not request.is_json:
            response = jsonify({"error": "Content-Type must be application/json"})
            response.status_code = 400
            return add_rate_limit_headers(response, remaining, reset_time)
        
        params = request.get_json()
        model_name = params.get('model')
        precision = params.get('precision', 'fp32')
        execution_provider = params.get('execution_provider', 'cpu')
        hf_token = params.get('token')  # Optional HuggingFace token
        
        # Validate required parameters
        if not model_name:
            response = jsonify({"error": "model parameter is required"})
            response.status_code = 400
            return add_rate_limit_headers(response, remaining, reset_time)

        # Validate model name format (security critical)
        if not isinstance(model_name, str):
            response = jsonify({"error": "model parameter must be a string"})
            response.status_code = 400
            return add_rate_limit_headers(response, remaining, reset_time)

        if len(model_name) > MAX_MODEL_NAME_LENGTH:
            response = jsonify({
                "error": f"model name too long. Maximum length: {MAX_MODEL_NAME_LENGTH} characters"
            })
            response.status_code = 400
            return add_rate_limit_headers(response, remaining, reset_time)

        if not MODEL_NAME_PATTERN.match(model_name):
            response = jsonify({
                "error": "Invalid model name format. Use alphanumeric characters, dots, hyphens, underscores, and forward slashes only. Examples: 'gpt2', 'microsoft/phi-2'"
            })
            response.status_code = 400
            return add_rate_limit_headers(response, remaining, reset_time)

        # Prevent path traversal attacks
        if '..' in model_name or model_name.startswith('/') or model_name.endswith('/'):
            response = jsonify({
                "error": "Invalid model name: path traversal patterns not allowed"
            })
            response.status_code = 400
            return add_rate_limit_headers(response, remaining, reset_time)

        # Prevent multiple consecutive slashes
        if '//' in model_name:
            response = jsonify({
                "error": "Invalid model name: consecutive slashes not allowed"
            })
            response.status_code = 400
            return add_rate_limit_headers(response, remaining, reset_time)

        # Validate precision
        if precision not in SUPPORTED_PRECISIONS:
            response = jsonify({
                "error": f"Unsupported precision: {precision}. Supported: {SUPPORTED_PRECISIONS}"
            })
            response.status_code = 400
            return add_rate_limit_headers(response, remaining, reset_time)
        
        # Validate execution provider
        if execution_provider not in SUPPORTED_EXECUTION_PROVIDERS:
            response = jsonify({
                "error": f"Unsupported execution_provider: {execution_provider}. Supported: {SUPPORTED_EXECUTION_PROVIDERS}"
            })
            response.status_code = 400
            return add_rate_limit_headers(response, remaining, reset_time)
        
        # Validate precision + execution provider combination
        if (precision, execution_provider) not in VALID_COMBINATIONS:
            response = jsonify({
                "error": f"Invalid combination: {precision} + {execution_provider}. Valid combinations: {VALID_COMBINATIONS}"
            })
            response.status_code = 400
            return add_rate_limit_headers(response, remaining, reset_time)
        
        logger.info(f"Generating ONNX model for {model_name} with precision {precision} and execution provider {execution_provider}")
        
        # Create temporary directory for this request
        with tempfile.TemporaryDirectory(dir=TEMP_DIR) as temp_dir:
            output_path = os.path.join(temp_dir, 'model_output')
            
            # Build the command
            command = [
                "python", "-m", "onnxruntime_genai.models.builder",
                "--model", model_name,
                "--precision", precision,
                "--execution_provider", execution_provider,
                "--output", output_path
            ]
            
            # Don't add --token parameter at all, use only environment variables
            logger.info(f"Executing command: {' '.join(command)}")
            
            # Set environment variables for HuggingFace
            env = os.environ.copy()
            if hf_token:
                env['HF_TOKEN'] = hf_token
                env['HUGGING_FACE_HUB_TOKEN'] = hf_token
            else:
                # Try to bypass token requirements for public models
                env['HF_HUB_DISABLE_TELEMETRY'] = '1'
                env['TRANSFORMERS_OFFLINE'] = '0'  # Ensure we can download
                env['HF_HUB_OFFLINE'] = '0'  # Ensure we can download
            
            # Execute the model generation
            try:
                result = subprocess.run(
                    command, 
                    check=True, 
                    capture_output=True, 
                    text=True,
                    timeout=1800,  # 30 minutes timeout
                    env=env
                )
                
                logger.info(f"Model generation completed successfully")
                logger.debug(f"Command output: {result.stdout}")
                
            except subprocess.TimeoutExpired:
                logger.error("Model generation timed out")
                response = jsonify({"error": "Model generation timed out (30 minutes limit)"})
                response.status_code = 408
                return add_rate_limit_headers(response, remaining, reset_time)
                
            except subprocess.CalledProcessError as e:
                logger.error(f"Model generation failed: {e.stderr}")
                response = jsonify({
                    "error": "Model generation failed",
                    "details": e.stderr,
                    "stdout": e.stdout
                })
                response.status_code = 500
                return add_rate_limit_headers(response, remaining, reset_time)
            
            # Check if output directory exists and has content
            if not os.path.exists(output_path) or not os.listdir(output_path):
                logger.error("No output generated")
                response = jsonify({"error": "No output generated from model conversion"})
                response.status_code = 500
                return add_rate_limit_headers(response, remaining, reset_time)
            
            # Create archive of the output
            archive_name = f"{model_name.replace('/', '_')}_{precision}_{execution_provider}"
            archive_path = os.path.join(temp_dir, archive_name)
            
            try:
                shutil.make_archive(archive_path, 'zip', output_path)
                archive_file = f"{archive_path}.zip"
                
                if not os.path.exists(archive_file):
                    logger.error("Archive creation failed")
                    response = jsonify({"error": "Failed to create output archive"})
                    response.status_code = 500
                    return add_rate_limit_headers(response, remaining, reset_time)
                
                logger.info(f"Archive created successfully: {archive_file}")
                
                # Return the zip file with rate limit headers
                response = send_file(
                    archive_file,
                    as_attachment=True,
                    download_name=f"{archive_name}.zip",
                    mimetype='application/zip'
                )
                return add_rate_limit_headers(response, remaining, reset_time)
                
            except Exception as e:
                logger.error(f"Archive creation error: {str(e)}")
                response = jsonify({"error": f"Archive creation failed: {str(e)}"})
                response.status_code = 500
                return add_rate_limit_headers(response, remaining, reset_time)
                
    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}")
        response = jsonify({"error": f"Internal server error: {str(e)}"})
        response.status_code = 500
        return add_rate_limit_headers(response, remaining, reset_time)

@app.route('/models', methods=['GET'])
def list_supported_models():
    """List supported model types, precisions, and execution providers"""
    # Check rate limit
    is_allowed, remaining, reset_time = check_rate_limit(RATE_LIMIT_MODELS)
    if not is_allowed:
        logger.warning(f"Rate limit exceeded for IP: {get_client_ip()}")
        response = jsonify({
            "error": "Rate limit exceeded",
            "message": f"Too many requests. Maximum {RATE_LIMIT_MODELS} requests per {RATE_LIMIT_WINDOW} seconds.",
            "retry_after": reset_time - int(time.time())
        })
        response.status_code = 429
        return add_rate_limit_headers(response, 0, reset_time)
    
    response = jsonify({
        "supported_precisions": SUPPORTED_PRECISIONS,
        "supported_execution_providers": SUPPORTED_EXECUTION_PROVIDERS,
        "valid_combinations": VALID_COMBINATIONS,
        "examples": [
            "microsoft/DialoGPT-medium",
            "microsoft/DialoGPT-small",
            "microsoft/phi-2",
            "meta-llama/Llama-3.2-1B-Instruct",
            "gpt2"
        ],
        "note": "Any HuggingFace model compatible with onnxruntime-genai should work",
        "default_execution_provider": "cpu",
        "token_info": "Some models require a HuggingFace token. Pass it as 'token' parameter in the request."
    })
    return add_rate_limit_headers(response, remaining, reset_time)

@app.errorhandler(404)
def not_found(error):
    return jsonify({"error": "Endpoint not found"}), 404

@app.errorhandler(500)
def internal_error(error):
    logger.error(f"Internal server error: {str(error)}")
    return jsonify({"error": "Internal server error"}), 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8080, debug=False)
