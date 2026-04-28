"""HTTP server for receiving token reports from remote agents"""

import json
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse
import sys
import logging

from .collector import TokenCollector

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class TokenCollectorHandler(BaseHTTPRequestHandler):
    collector = TokenCollector()

    def do_POST(self):
        """Handle POST requests for token logging"""
        parsed_path = urlparse(self.path)

        if parsed_path.path == "/api/v1/tokens":
            self._handle_single_token()
        elif parsed_path.path == "/api/v1/tokens/batch":
            self._handle_batch_tokens()
        elif parsed_path.path == "/api/v1/agents/register":
            self._handle_agent_register()
        else:
            self.send_response(404)
            self.end_headers()

    def do_GET(self):
        """Handle GET requests for status/summary"""
        parsed_path = urlparse(self.path)

        if parsed_path.path == "/health":
            self.send_response(200)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"status": "ok"}).encode())

        elif parsed_path.path == "/api/v1/summary":
            self._handle_summary()
        elif parsed_path.path == "/api/v1/agents":
            self._handle_list_agents()
        else:
            self.send_response(404)
            self.end_headers()

    def _handle_single_token(self):
        """Handle single token log"""
        content_length = int(self.headers["Content-Length"])
        body = self.rfile.read(content_length).decode()

        try:
            data = json.loads(body)

            # Verify agent
            if not self.collector.verify_agent(data["agent_id"], data["api_token"]):
                self.send_response(401)
                self.end_headers()
                return

            # Log token
            record_id = self.collector.log_remote(
                agent_id=data["agent_id"],
                source_agent=data["source_agent"],
                source_type=data["source_type"],
                model=data["model"],
                input_tokens=data["input_tokens"],
                output_tokens=data["output_tokens"],
                operation=data.get("operation", "messages"),
                module=data.get("module", "unknown"),
                task_id=data.get("task_id", "default"),
                metadata=data.get("metadata"),
            )

            self.send_response(200)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"record_id": record_id}).encode())

            logger.info(
                f"Logged token from {data['source_agent']}: {data['input_tokens']+data['output_tokens']} tokens"
            )

        except Exception as e:
            self.send_response(400)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": str(e)}).encode())

    def _handle_batch_tokens(self):
        """Handle batch token logs"""
        content_length = int(self.headers["Content-Length"])
        body = self.rfile.read(content_length).decode()

        try:
            data = json.loads(body)

            # Verify agent
            if not self.collector.verify_agent(data["agent_id"], data["api_token"]):
                self.send_response(401)
                self.end_headers()
                return

            # Log all records
            record_ids = []
            for record in data["records"]:
                record_id = self.collector.log_remote(
                    agent_id=data["agent_id"],
                    source_agent=record.get("source_agent", "unknown"),
                    source_type=record.get("source_type", "unknown"),
                    model=record["model"],
                    input_tokens=record["input_tokens"],
                    output_tokens=record["output_tokens"],
                    operation=record.get("operation", "messages"),
                    module=record.get("module", "unknown"),
                    task_id=record.get("task_id", "default"),
                    metadata=record.get("metadata"),
                )
                record_ids.append(record_id)

            self.send_response(200)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"count": len(record_ids)}).encode())

            logger.info(f"Batch logged {len(record_ids)} records from agent")

        except Exception as e:
            self.send_response(400)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": str(e)}).encode())

    def _handle_agent_register(self):
        """Register new agent"""
        content_length = int(self.headers["Content-Length"])
        body = self.rfile.read(content_length).decode()

        try:
            data = json.loads(body)
            result = self.collector.register_agent(data["name"])

            self.send_response(201)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(result).encode())

            logger.info(f"Registered agent: {data['name']}")

        except Exception as e:
            self.send_response(400)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": str(e)}).encode())

    def _handle_summary(self):
        """Get summary of all agents"""
        try:
            summary = self.collector.get_agent_summary()

            self.send_response(200)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(summary).encode())

        except Exception as e:
            self.send_response(500)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": str(e)}).encode())

    def _handle_list_agents(self):
        """List all agents"""
        try:
            agents = self.collector.get_all_agents()

            self.send_response(200)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"agents": agents}).encode())

        except Exception as e:
            self.send_response(500)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": str(e)}).encode())

    def log_message(self, format, *args):
        """Suppress default logging"""
        pass


def start_server(host: str = "localhost", port: int = 8765):
    """Start token collector server"""
    server = HTTPServer((host, port), TokenCollectorHandler)
    logger.info(f"Token collector listening on {host}:{port}")
    logger.info(f"Health check: http://{host}:{port}/health")
    logger.info(f"Register agent: POST http://{host}:{port}/api/v1/agents/register")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Shutting down token collector")
        server.shutdown()
