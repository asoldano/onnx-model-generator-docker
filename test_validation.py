#!/usr/bin/env python3
"""
Unit tests for input validation in the ONNX model generator
"""
import pytest
import sys
import os
import tempfile
import time

# Set temp directories to local paths before importing main
os.environ['TEMP_DIR'] = tempfile.gettempdir()
os.environ['OUTPUT_DIR'] = tempfile.gettempdir()

# Add the parent directory to the path so we can import main
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from main import app


@pytest.fixture
def client():
    """Create a test client for the Flask app"""
    app.config['TESTING'] = True
    with app.test_client() as client:
        yield client


class TestModelNameValidation:
    """Test suite for model name validation"""

    def test_valid_model_names(self, client):
        """Test that valid model names pass validation (not rejected with 400 validation error)"""
        valid_names = [
            "gpt2",
            "microsoft/phi-2",
            "meta-llama/Llama-3.2-1B-Instruct",
            "TinyLlama/TinyLlama-1.1B-Chat-v1.0",
            "openai-community/gpt2",
            "bert-base-uncased",
            "model_name_123",
            "org/model.v2",
        ]

        # We're only testing validation, not actual model generation
        # Valid names should NOT be rejected with validation errors
        for model_name in valid_names:
            from main import MODEL_NAME_PATTERN, MAX_MODEL_NAME_LENGTH

            # Test the validation logic directly instead of hitting the endpoint
            # This avoids timeouts from actual model generation attempts
            assert isinstance(model_name, str), f"Test error: {model_name} should be string"
            assert len(model_name) <= MAX_MODEL_NAME_LENGTH, f"Valid name '{model_name}' exceeds max length"
            assert MODEL_NAME_PATTERN.match(model_name), f"Valid name '{model_name}' rejected by pattern"
            assert '..' not in model_name, f"Valid name '{model_name}' contains .."
            assert not model_name.startswith('/'), f"Valid name '{model_name}' starts with /"
            assert not model_name.endswith('/'), f"Valid name '{model_name}' ends with /"
            assert '//' not in model_name, f"Valid name '{model_name}' contains //"

    def test_missing_model_parameter(self, client):
        """Test that missing model parameter is rejected"""
        response = client.post('/generate',
                              json={'precision': 'fp32'},
                              headers={'Content-Type': 'application/json'})
        assert response.status_code == 400
        assert 'model parameter is required' in response.json['error']

    def test_empty_model_name(self, client):
        """Test that empty model name is rejected"""
        response = client.post('/generate',
                              json={'model': '', 'precision': 'fp32'},
                              headers={'Content-Type': 'application/json'})
        assert response.status_code == 400

    def test_non_string_model_name(self, client):
        """Test that non-string model names are rejected"""
        invalid_types = [123, ['model'], {'name': 'model'}, True, None]

        for invalid_value in invalid_types:
            response = client.post('/generate',
                                  json={'model': invalid_value, 'precision': 'fp32'},
                                  headers={'Content-Type': 'application/json'})
            assert response.status_code == 400
            time.sleep(0.1)  # Add delay to avoid rate limiting

    def test_path_traversal_attacks(self, client):
        """Test that path traversal attempts are blocked"""
        malicious_names = [
            "../etc/passwd",
            "model/../../../etc/passwd",
            "../../sensitive",
            "org/../model",
            "/etc/passwd",
            "/absolute/path",
            "model/",
            "model//submodel",
        ]

        for malicious_name in malicious_names:
            response = client.post('/generate',
                                  json={'model': malicious_name, 'precision': 'fp32'},
                                  headers={'Content-Type': 'application/json'})
            assert response.status_code == 400, \
                f"Malicious model name '{malicious_name}' was not blocked"
            time.sleep(0.1)  # Add delay to avoid rate limiting
            assert 'Invalid model name' in response.json['error'] or 'path traversal' in response.json['error']

    def test_invalid_characters(self, client):
        """Test that invalid characters are rejected"""
        invalid_names = [
            "model;rm -rf /",
            "model`whoami`",
            "model$(whoami)",
            "model & echo 'hacked'",
            "model | cat /etc/passwd",
            "model\nmalicious",
            "model\x00null",
            "model<script>",
            "model@domain",
            "model#tag",
            "model*wildcard",
        ]

        for invalid_name in invalid_names:
            response = client.post('/generate',
                                  json={'model': invalid_name, 'precision': 'fp32'},
                                  headers={'Content-Type': 'application/json'})
            assert response.status_code == 400, \
                f"Invalid model name '{invalid_name}' was not blocked"
            time.sleep(0.1)  # Add delay to avoid rate limiting
            assert 'Invalid model name' in response.json['error']

    def test_model_name_too_long(self, client):
        """Test that excessively long model names are rejected"""
        long_name = "a" * 201  # MAX_MODEL_NAME_LENGTH is 200

        response = client.post('/generate',
                              json={'model': long_name, 'precision': 'fp32'},
                              headers={'Content-Type': 'application/json'})
        assert response.status_code == 400
        time.sleep(0.1)  # Add delay to avoid rate limiting
        assert 'too long' in response.json['error']

    def test_model_name_max_length_accepted(self, client):
        """Test that model names at max length are accepted"""
        max_length_name = "a" * 200  # Exactly at limit

        response = client.post('/generate',
                              json={'model': max_length_name, 'precision': 'fp32'},
                              headers={'Content-Type': 'application/json'})
        # Should not fail with length validation
        assert 'too long' not in response.json.get('error', '')


class TestOtherValidation:
    """Test other parameter validation"""

    def test_invalid_precision(self, client):
        """Test that invalid precision values are rejected"""
        response = client.post('/generate',
                              json={'model': 'gpt2', 'precision': 'invalid'},
                              headers={'Content-Type': 'application/json'})
        assert response.status_code == 400
        assert 'Unsupported precision' in response.json['error']
        time.sleep(0.1)  # Add delay to avoid rate limiting

    def test_invalid_execution_provider(self, client):
        """Test that invalid execution providers are rejected"""
        response = client.post('/generate',
                              json={'model': 'gpt2', 'precision': 'fp32', 'execution_provider': 'invalid'},
                              headers={'Content-Type': 'application/json'})
        assert response.status_code == 400
        assert 'Unsupported execution_provider' in response.json['error']
        time.sleep(0.1)  # Add delay to avoid rate limiting

    def test_invalid_combination(self, client):
        """Test that invalid precision + provider combinations are rejected"""
        response = client.post('/generate',
                              json={'model': 'gpt2', 'precision': 'fp16', 'execution_provider': 'cpu'},
                              headers={'Content-Type': 'application/json'})
        assert response.status_code == 400
        assert 'Invalid combination' in response.json['error']
        time.sleep(0.1)  # Add delay to avoid rate limiting

    def test_missing_content_type(self, client):
        """Test that non-JSON requests are rejected"""
        response = client.post('/generate', data='not json')
        assert response.status_code == 400
        assert 'Content-Type must be application/json' in response.json['error']
        time.sleep(0.1)  # Add delay to avoid rate limiting


if __name__ == '__main__':
    # Run tests with pytest
    pytest.main([__file__, '-v'])
