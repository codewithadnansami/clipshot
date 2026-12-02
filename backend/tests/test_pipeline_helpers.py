import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from app.services.highlights import select_segments
from app.services.renderer import make_ass
from app.services.security import validate_remote_url
from app.services.transcription import transcribe
from app.services.youtube import canonical_youtube_url


class YoutubeUrlTests(unittest.TestCase):
    def test_supported_url_forms_normalize_to_canonical_video_url(self):
        expected = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        for value in (
            "https://youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtu.be/dQw4w9WgXcQ",
            "youtube.com/shorts/dQw4w9WgXcQ",
        ):
            with self.subTest(value=value):
                self.assertEqual(canonical_youtube_url(value), expected)

    def test_invalid_hosts_and_video_ids_are_rejected(self):
        for value in (
            "https://youtube.com.evil.example/watch?v=dQw4w9WgXcQ",
            "https://youtu.be/not-a-valid-id",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                canonical_youtube_url(value)


class ProcessingHelperTests(unittest.TestCase):
    def test_private_remote_addresses_are_rejected(self):
        for value in ("http://127.0.0.1/video.mp4", "http://localhost/video.mp4"):
            with self.subTest(value=value), self.assertRaises(HTTPException):
                validate_remote_url(value)

    def test_highlight_selection_uses_transcript_and_produces_scores(self):
        transcript = [
            {"start": 0.0, "end": 4.0, "text": "Here is an important lesson about how this works."},
            {"start": 4.2, "end": 8.0, "text": "What is the key idea? The answer is useful."},
        ]
        clips = select_segments(transcript, count=2, max_duration=30, duration=10)
        self.assertEqual(len(clips), 2)
        self.assertTrue(all(clip["score"] > 0 for clip in clips))
        self.assertLessEqual(clips[0]["end"], clips[1]["start"] + 2)

    def test_caption_events_are_relative_to_clip_and_have_word_highlights(self):
        ass = make_ass(
            [{
                "start": 12,
                "end": 15,
                "text": "one two",
                "words": [
                    {"start": 12, "end": 13, "text": "one"},
                    {"start": 13, "end": 15, "text": " two"},
                ],
            }],
            clip_start=12,
            clip_end=15,
        )
        self.assertIn("Dialogue: 0,0:00:00.00,0:00:03.00", ass)
        self.assertIn(r"{\kf100}one {\kf200}two", ass)

    @patch("app.services.transcription.settings.whisper_compute_type", "int8")
    @patch("app.services.transcription.settings.whisper_device", "cpu")
    @patch("faster_whisper.WhisperModel")
    def test_transcription_reports_segments_as_they_are_yielded(self, model_class):
        first = SimpleNamespace(start=0, end=2, text=" first", words=[])
        second = SimpleNamespace(start=2, end=4, text=" second", words=[])
        model_class.return_value.transcribe.return_value = (iter([first, second]), None)
        seen = []

        result = transcribe("audio.wav", progress_callback=seen.append)

        self.assertEqual(len(result), 2)
        self.assertEqual(seen, result)


if __name__ == "__main__":
    unittest.main()
