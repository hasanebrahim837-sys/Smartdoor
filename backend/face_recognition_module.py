"""
Face Recognition Module
=======================
Handles face detection, encoding, comparison, and basic liveness checks
using OpenCV and the face_recognition library.
"""

import logging
import base64
from typing import Optional, Tuple, List

import cv2
import numpy as np
import face_recognition 

logger = logging.getLogger(__name__)


class FaceRecognitionService:
    """
    Service for face detection, encoding, and matching.
    
    Uses the face_recognition library (built on dlib) for robust face encoding
    and comparison. OpenCV is used for image preprocessing and liveness checks.
    """

    def __init__(self, match_threshold: float = 0.6):
        """
        Args:
            match_threshold: Maximum face distance to consider a match.
                            Lower = stricter. Default 0.6 is a good balance.
        """
        self.match_threshold = match_threshold
        logger.info(f"FaceRecognitionService initialized (threshold: {match_threshold})")

    def decode_image(self, image_data: str) -> Optional[np.ndarray]:
        """
        Decode a base64-encoded image to a numpy array (RGB).

        Args:
            image_data: Base64-encoded image string (may include data URI prefix).

        Returns:
            RGB numpy array, or None if decoding fails.
        """
        try:
            # Strip data URI prefix if present (e.g., "data:image/jpeg;base64,...")
            if "," in image_data:
                image_data = image_data.split(",", 1)[1]

            image_bytes = base64.b64decode(image_data)
            nparr = np.frombuffer(image_bytes, np.uint8)
            img_bgr = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

            if img_bgr is None:
                logger.warning("Failed to decode image data")
                return None

            # Convert BGR (OpenCV default) to RGB (face_recognition expects RGB)
            img_rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
            return img_rgb

        except Exception as e:
            logger.error(f"Image decode error: {e}")
            return None

    def detect_faces(self, image: np.ndarray) -> List:
        """
        Detect face locations in an image.

        Args:
            image: RGB numpy array.

        Returns:
            List of face location tuples (top, right, bottom, left).
        """
        face_locations = face_recognition.face_locations(image, model="hog")
        logger.info(f"Detected {len(face_locations)} face(s)")
        return face_locations

    def has_face(self, image: np.ndarray) -> bool:
        """
        Fast check to determine whether at least one face is present in the frame.
        Downscales large frames before running HOG detection.
        """
        height, width = image.shape[:2]
        if width > 320:
            scale = 320.0 / width
            small_image = cv2.resize(
                image, (320, max(1, int(height * scale))), interpolation=cv2.INTER_AREA
            )
        else:
            small_image = image

        face_locations = face_recognition.face_locations(small_image, model="hog")
        return len(face_locations) > 0

    def encode_face(
        self, image: np.ndarray, face_locations: Optional[List] = None
    ) -> Optional[np.ndarray]:
        """
        Generate a 128-dimensional face encoding from an image.
        Uses the first face detected in the image.

        Args:
            image: RGB numpy array.
            face_locations: Optional precomputed face locations to avoid re-detecting.

        Returns:
            128-d numpy array encoding, or None if no face found.
        """
        if face_locations is None:
            face_locations = self.detect_faces(image)
        if not face_locations:
            logger.warning("No face detected for encoding")
            return None

        # Use the first (largest/most prominent) face
        encodings = face_recognition.face_encodings(image, face_locations)
        if not encodings:
            logger.warning("Could not generate face encoding")
            return None

        return encodings[0]

    def compare_faces(
        self,
        known_encoding: np.ndarray,
        test_encoding: np.ndarray
    ) -> Tuple[bool, float]:
        """
        Compare two face encodings.

        Args:
            known_encoding: The registered user's face encoding.
            test_encoding: The face encoding to verify.

        Returns:
            Tuple of (is_match: bool, distance: float).
            Lower distance = closer match. Match if distance < threshold.
        """
        distance = face_recognition.face_distance(
            [known_encoding], test_encoding
        )[0]
        is_match = distance < self.match_threshold
        confidence = max(0.0, 1.0 - distance)  # Convert distance to confidence

        logger.info(
            f"Face comparison: distance={distance:.4f}, "
            f"confidence={confidence:.4f}, match={is_match}"
        )
        return is_match, float(confidence)

    def find_match(
        self,
        test_encoding: np.ndarray,
        known_encodings: List[Tuple[int, str, np.ndarray]]
    ) -> Optional[Tuple[int, str, float]]:
        """
        Find the best matching face among registered users.

        Args:
            test_encoding: The face encoding to verify.
            known_encodings: List of (user_id, name, encoding) tuples.

        Returns:
            Tuple of (user_id, name, confidence) for the best match,
            or None if no match found.
        """
        if not known_encodings:
            logger.warning("No registered users to compare against")
            return None

        best_match = None
        best_distance = float("inf")

        for user_id, name, known_encoding in known_encodings:
            distance = face_recognition.face_distance(
                [known_encoding], test_encoding
            )[0]

            if distance < best_distance:
                best_distance = distance
                best_match = (user_id, name, distance)

        if best_match and best_distance < self.match_threshold:
            user_id, name, distance = best_match
            confidence = max(0.0, 1.0 - distance)
            logger.info(f"Match found: {name} (ID: {user_id}, confidence: {confidence:.4f})")
            return (user_id, name, confidence)

        logger.info(f"No match found (best distance: {best_distance:.4f})")
        return None

    def basic_liveness_check(
        self, image: np.ndarray, face_locations: Optional[List] = None
    ) -> bool:
        """
        Perform a basic liveness check to detect obvious spoofing.
        
        This is a simple check based on image properties. It is NOT
        a robust anti-spoofing solution. For production use, consider
        dedicated liveness detection SDKs or multi-frame analysis.

        Checks:
        - Image has reasonable dimensions and isn't tiny
        - Image has sufficient color variation (not a solid color)
        - Face occupies a reasonable portion of the image

        Args:
            image: RGB numpy array.

        Returns:
            True if the image passes basic liveness checks.
        """
        height, width = image.shape[:2]

        # Check minimum image size
        if height < 100 or width < 100:
            logger.warning("Liveness check failed: image too small")
            return False

        # Check color variation (a printed photo may have less variation)
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
        laplacian_var = cv2.Laplacian(gray, cv2.CV_64F).var()
        if laplacian_var < 10:
            logger.warning(f"Liveness check failed: low image detail (var={laplacian_var:.2f})")
            return False

        # Check that face exists and is a reasonable size
        if face_locations is None:
            face_locations = self.detect_faces(image)
        if not face_locations:
            logger.warning("Liveness check failed: no face detected")
            return False

        # Check face size relative to image
        top, right, bottom, left = face_locations[0]
        face_area = (bottom - top) * (right - left)
        image_area = height * width
        face_ratio = face_area / image_area

        if face_ratio < 0.02:  # Face too small (might be a photo of a photo)
            logger.warning(f"Liveness check failed: face too small (ratio={face_ratio:.4f})")
            return False

        if face_ratio > 0.95:  # Face fills entire image (suspicious)
            logger.warning(f"Liveness check failed: face too large (ratio={face_ratio:.4f})")
            return False

        logger.info("Liveness check passed")
        return True

    def encoding_to_bytes(self, encoding: np.ndarray) -> bytes:
        """Convert a face encoding numpy array to bytes for database storage."""
        return encoding.tobytes()

    def bytes_to_encoding(self, encoding_bytes: bytes) -> np.ndarray:
        """Convert stored bytes back to a face encoding numpy array."""
        return np.frombuffer(encoding_bytes, dtype=np.float64)
