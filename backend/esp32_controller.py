"""
ESP32 Controller Module
=======================
Handles HTTP communication between the Python backend and the ESP32.

The ESP32 runs an HTTP server with these endpoints:
  POST /unlock              - Unlock the door (move servo to open position)
  POST /lock                - Lock the door (move servo to closed position)
  GET  /status              - Get current door status
  POST /notify-unauthorized - Trigger Blynk unauthorized access notification

All requests require the X-API-Key header for authentication.
"""

import requests
import logging
from typing import Optional

logger = logging.getLogger(__name__)


class ESP32Controller:
    """
    Controls the ESP32 smart door via HTTP requests over local Wi-Fi.
    
    Usage:
        controller = ESP32Controller(
            esp32_ip="192.168.1.100",
            api_secret="your-shared-secret"
        )
        result = controller.unlock(source="face_recognition")
        status = controller.get_status()
    """

    def __init__(
        self,
        esp32_ip: str,
        api_secret: str,
        port: int = 80,
        timeout: int = 10
    ):
        """
        Initialize the ESP32 controller.

        Args:
            esp32_ip: IP address of the ESP32 on the local network.
            api_secret: Shared secret for authenticating with the ESP32.
            port: HTTP port the ESP32 is listening on (default: 80).
            timeout: Request timeout in seconds (default: 10).
        """
        self.base_url = f"http://{esp32_ip}:{port}"
        self.api_secret = api_secret
        self.timeout = timeout
        self.headers = {
            "X-API-Key": self.api_secret,
            "Content-Type": "application/json"
        }
        logger.info(f"ESP32 controller initialized: {self.base_url}")

    def _make_request(
        self,
        method: str,
        endpoint: str,
        json_data: Optional[dict] = None
    ) -> dict:
        """
        Make an authenticated HTTP request to the ESP32.

        Args:
            method: HTTP method ('GET' or 'POST').
            endpoint: URL path (e.g., '/unlock').
            json_data: Optional JSON body for POST requests.

        Returns:
            Parsed JSON response from the ESP32.

        Raises:
            ConnectionError: If the ESP32 is unreachable.
            TimeoutError: If the request times out.
            RuntimeError: If the ESP32 returns an error status.
        """
        url = f"{self.base_url}{endpoint}"
        
        try:
            logger.info(f"Sending {method} request to {url}")
            
            if method.upper() == "GET":
                response = requests.get(
                    url,
                    headers=self.headers,
                    timeout=self.timeout
                )
            elif method.upper() == "POST":
                response = requests.post(
                    url,
                    headers=self.headers,
                    json=json_data,
                    timeout=self.timeout
                )
            else:
                raise ValueError(f"Unsupported HTTP method: {method}")

            logger.info(f"Response [{response.status_code}]: {response.text}")

            if response.status_code == 401:
                raise RuntimeError("Authentication failed: missing or invalid API key")
            elif response.status_code == 403:
                raise RuntimeError("Authentication failed: invalid API key")
            elif response.status_code == 404:
                raise RuntimeError(f"Endpoint not found: {endpoint}")
            elif response.status_code >= 400:
                raise RuntimeError(
                    f"ESP32 returned error {response.status_code}: {response.text}"
                )

            return response.json()

        except requests.exceptions.ConnectionError:
            error_msg = f"Cannot connect to ESP32 at {url}. Is it powered on and connected to Wi-Fi?"
            logger.error(error_msg)
            raise ConnectionError(error_msg)

        except requests.exceptions.Timeout:
            error_msg = f"Request to ESP32 timed out after {self.timeout}s"
            logger.error(error_msg)
            raise TimeoutError(error_msg)

    def unlock(self, source: str = "backend") -> dict:
        """
        Send unlock command to the ESP32.

        Args:
            source: Identifier for what triggered the unlock (e.g., 'face_recognition').

        Returns:
            ESP32 response dict with status and door state.
        """
        logger.info(f"Sending UNLOCK command (source: {source})")
        return self._make_request("POST", "/unlock", {"source": source})

    def lock(self) -> dict:
        """
        Send lock command to the ESP32.

        Returns:
            ESP32 response dict with status and door state.
        """
        logger.info("Sending LOCK command")
        return self._make_request("POST", "/lock")

    def get_status(self) -> dict:
        """
        Get current door status from the ESP32.

        Returns:
            Dict with 'status' ('locked'/'unlocked') and 'door' ('open'/'closed').
        """
        logger.info("Requesting door status")
        return self._make_request("GET", "/status")

    def notify_unauthorized(self) -> dict:
        """
        Notify the ESP32 to trigger a Blynk unauthorized access alert.

        Returns:
            ESP32 response confirming notification was sent.
        """
        logger.info("Sending unauthorized access notification")
        return self._make_request("POST", "/notify-unauthorized")

    def is_reachable(self) -> bool:
        """
        Check if the ESP32 is reachable on the network.

        Returns:
            True if the ESP32 responds, False otherwise.
        """
        try:
            self.get_status()
            return True
        except (ConnectionError, TimeoutError, RuntimeError):
            return False
