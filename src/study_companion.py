"""
AI Study Companion powered by Google Gemini & OpenAI (Hybrid).

Uses Google Gemini (Free Tier) or OpenAI for:
1. Multimodal Diagram Narration: Generates spoken audio explanations for charts, figures, and diagrams.
2. Executive Chapter Summaries: Key concepts, takeaways, and study questions.
3. Interactive Q&A: In-depth conversational tutoring over the document.
"""

import os
from typing import Any, Dict, List, Optional
from pdf_analyzer import AnalyzedDocument, VisualElement


class StudyCompanion:
    """Intelligent study assistant and multimodal visual interpreter."""

    AVAILABLE_GEMINI_MODELS = [
        "gemini-3.5-flash-lite",
        "gemini-3.8-flash",
    ]

    def __init__(
        self,
        gemini_api_key: Optional[str] = None,
        openai_api_key: Optional[str] = None,
    ):
        self.gemini_key = gemini_api_key or os.getenv("GEMINI_API_KEY")
        self.openai_key = openai_api_key or os.getenv("OPENAI_API_KEY")

        self.gemini_client = None
        self.openai_client = None

        # 1. Initialize Google Gemini (Preferred free provider)
        if self.gemini_key:
            try:
                from google import genai
                self.gemini_client = genai.Client(api_key=self.gemini_key)
            except Exception as e:
                print(f"[StudyCompanion] Could not initialize Gemini: {e}")

        # 2. Initialize OpenAI as secondary fallback
        if not self.gemini_client and self.openai_key:
            try:
                from openai import OpenAI
                self.openai_client = OpenAI(api_key=self.openai_key)
            except Exception:
                pass

    def narrate_visual_element(self, visual: VisualElement, page_context: str = "") -> str:
        """
        Generates a concise spoken explanation of a diagram, chart, or figure
        so the audio listener understands the insight without looking at the screen.
        """
        prompt = (
            "You are an expert audio narrator and study tutor for an audiobook app. "
            "Describe the following diagram, chart, or visual figure in 1-3 spoken, natural sentences. "
            "Focus strictly on the key message, numbers, trend, or concept shown so the listener "
            "understands it clearly without needing to look at a screen. "
            f"\n\nSurrounding page context for reference:\n{page_context[:1000]}"
        )

        # A) Use Google Gemini Vision (Free) with model fallback
        if self.gemini_client:
            from google.genai import types
            mime_type = f"image/{visual.format if visual.format != 'jpg' else 'jpeg'}"
            image_part = types.Part.from_bytes(data=visual.image_bytes, mime_type=mime_type)

            for model_id in self.AVAILABLE_GEMINI_MODELS:
                try:
                    response = self.gemini_client.models.generate_content(
                        model=model_id,
                        contents=[image_part, prompt],
                    )
                    narration = response.text.strip()
                    visual.ai_narration = narration
                    return narration
                except Exception as e:
                    print(f"[StudyCompanion] Gemini {model_id} error: {e}")
                    continue

        # B) Fallback to OpenAI Vision
        if self.openai_client:
            try:
                import base64
                b64_image = base64.b64encode(visual.image_bytes).decode("utf-8")
                media_type = f"image/{visual.format if visual.format != 'jpg' else 'jpeg'}"

                response = self.openai_client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": prompt},
                                {
                                    "type": "image_url",
                                    "image_url": {
                                        "url": f"data:{media_type};base64,{b64_image}",
                                        "detail": "low",
                                    },
                                },
                            ],
                        }
                    ],
                    max_tokens=200,
                )
                narration = response.choices[0].message.content.strip()
                visual.ai_narration = narration
                return narration
            except Exception as e:
                return f"[Visual interpretation error: {e}]"

        return "[Visual diagram present - configure GEMINI_API_KEY to enable AI diagram narration]"

    def enrich_document_with_diagram_narration(self, document: AnalyzedDocument) -> None:
        """Processes all visual elements across all pages and attaches AI narrations."""
        for page in document.pages:
            for visual in page.visual_elements:
                self.narrate_visual_element(visual, page_context=page.text)

    def generate_chapter_summary(self, title: str, text: str) -> Dict[str, Any]:
        """Generates an executive audio-ready summary, key takeaways, and study questions."""
        prompt = (
            f"You are an elite academic study companion analyzing the following chapter: '{title}'.\n\n"
            "Provide a response formatted with:\n"
            "1. A concise, spoken-friendly summary (2-3 paragraphs).\n"
            "2. 3-5 bulleted Key Takeaways.\n"
            "3. 2-3 High-Yield Study/Review Questions.\n\n"
            f"Content:\n{text[:15000]}"
        )

        # Gemini with automatic model fallback
        if self.gemini_client:
            for model_id in self.AVAILABLE_GEMINI_MODELS:
                try:
                    response = self.gemini_client.models.generate_content(
                        model=model_id,
                        contents=prompt,
                    )
                    return {"raw_summary": response.text.strip()}
                except Exception as e:
                    last_err = str(e)
                    continue
            return {"error": f"Gemini error: {last_err}"}

        # OpenAI fallback
        if self.openai_client:
            try:
                response = self.openai_client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": "You are a professional study companion and educational assistant."},
                        {"role": "user", "content": prompt},
                    ],
                    max_tokens=600,
                    temperature=0.4,
                )
                return {"raw_summary": response.choices[0].message.content.strip()}
            except Exception as e:
                return {"error": f"OpenAI error: {e}"}

        return {
            "summary": "AI Study Companion disabled: GEMINI_API_KEY (free) not configured in .env",
            "takeaways": [],
            "study_questions": [],
        }

    def ask_document(self, document_context: str, question: str) -> str:
        """Interactive Q&A assistant to answer questions about the document during playback."""
        prompt = (
            "You are an AI study tutor assisting a user listening to an audiobook. "
            "Answer questions clearly, conversationally, and accurately based on the provided document context.\n\n"
            f"Document context:\n{document_context[:12000]}\n\n"
            f"Question: {question}"
        )

        # Gemini with automatic model fallback
        if self.gemini_client:
            for model_id in self.AVAILABLE_GEMINI_MODELS:
                try:
                    response = self.gemini_client.models.generate_content(
                        model=model_id,
                        contents=prompt,
                    )
                    return response.text.strip()
                except Exception as e:
                    last_err = str(e)
                    continue
            return f"Gemini tutor error: {last_err}"

        # OpenAI fallback
        if self.openai_client:
            try:
                response = self.openai_client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": "You are an AI study tutor assisting a user listening to an audiobook."},
                        {"role": "user", "content": prompt},
                    ],
                    max_tokens=400,
                )
                return response.choices[0].message.content.strip()
            except Exception as e:
                return f"OpenAI tutor error: {e}"

        return "Please configure GEMINI_API_KEY (free at aistudio.google.com) to chat with the study tutor."
