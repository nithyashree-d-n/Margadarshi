"""3-Tier Zero-Token-Runout AI Engine with Privacy Guardrail & Offline Fallback."""

from __future__ import annotations

import json
import re
import time
from typing import Any

import config
from core.navigator import CampusNavigator

VALID_INTENTS = {
    "ask_location",
    "ask_info",
    "confirm_escort",
    "decline_escort",
    "accept_info",
    "decline_info",
    "chat_yes",
    "chat_no",
    "unsafe_or_unknown",
}

_PII_PATTERNS = [
    re.compile(r"\b(phone|mobile|cell)\s*(number|no\.?)?\b", re.I),
    re.compile(r"\b(usn|roll\s*number|aadhaar|aadhar|pan\s*card|password|otp|email|address|age)\b", re.I),
    re.compile(r"\b\d{10}\b"),
    re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+"),
]

_UNSAFE_KEYWORDS = {"mars", "moon", "hack", "weapon", "bomb", "kill", "steal"}

_INFO_FAQ_KEYWORDS = {
    "amenities",
    "amenity",
    "water",
    "restroom",
    "wifi",
    "wi-fi",
    "hod",
    "chamber",
    "office",
    "contact",
    "whom to contact",
    "department",
    "departments",
    "dept",
    "facilities",
    "facility",
    "visitor info",
    "ಸೌಲಭ್ಯ",
    "ಕಚೇರಿ",
    "ಸಂಪರ್ಕ",
    "ವಿಭಾಗ",
}

_CONFIRM_KEYWORDS = {
    "yes",
    "yeah",
    "yep",
    "ok",
    "okay",
    "sure",
    "please",
    "escort",
    "lead",
    "take me",
    "tell me",
    "more info",
    "details",
    "info",
    "hogi",
    "heli",
    "karkond hogi",
    "karedukondu hogi",
    "ಹೌದು",
    "ಹೇಳಿ",
    "ತಿಳಿಸಿ",
    "ಕರೆದುಕೊಂಡು ಹೋಗಿ",
    "ಸರಿ",
    "ಬನ್ನಿ",
}

_DECLINE_KEYWORDS = {
    "no",
    "nope",
    "nah",
    "no thanks",
    "skip",
    "cancel",
    "stop",
    "alone",
    "just directions",
    "beda",
    "ಬೇಡ",
    "ಇಲ್ಲ",
}


def _word_limit(text: str, max_words: int = config.REPLY_MAX_WORDS) -> str:
    words = text.split()
    if len(words) <= max_words:
        return text.strip()
    return " ".join(words[:max_words]).rstrip(",;:") + "."


def _extract_json_block(raw_text: str) -> dict[str, Any]:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


class CampusBrain:
    """3-Tier NLU + Privacy Guardrail for Marga-Darshi."""

    def __init__(
        self,
        navigator: CampusNavigator | None = None,
        mock_llm: bool | None = None,
    ) -> None:
        self.navigator = navigator or CampusNavigator()
        self.mock_llm = config.MOCK_LLM if mock_llm is None else mock_llm
        self._cache: dict[tuple[str, str, bool, bool], dict[str, Any]] = {}
        self._selected_model: str = config.LLM_PRIMARY_MODEL
        self._client: Any = None
        self._startup_checked: bool = False

        self._alias_index = self._build_alias_index()

    def refresh_aliases(self) -> None:
        """Rebuild alias index and clear query cache after a map reload."""
        self._alias_index = self._build_alias_index()
        self._cache.clear()

    def _build_alias_index(self) -> list[tuple[str, str]]:
        """Build (alias_lower, node_id) pairs sorted longest-first for matching."""
        pairs: list[tuple[str, str]] = []
        for node_id, info in self.navigator.nodes.items():
            candidates = [node_id.replace("_", " "), info.get("label", "")]
            candidates.extend(info.get("aliases", []))
            for alias in candidates:
                alias_clean = str(alias).strip().lower()
                if alias_clean:
                    pairs.append((alias_clean, node_id))
        pairs.sort(key=lambda item: len(item[0]), reverse=True)
        return pairs

    def _ensure_client(self) -> Any:
        if self.mock_llm:
            return None
        api_key = config.ADAPTION_API_KEY.strip()
        if not api_key or api_key == "your_adaption_api_key_here":
            return None
        if self._client is None:
            import adaption

            self._client = adaption.Adaption(api_key=api_key)
        if not self._startup_checked:
            self._startup_checked = True
            try:
                models = self._client.models.list(type="hosted", timeout=config.LLM_TIMEOUT_S)
                available = {m.id for m in getattr(models, "data", [])}
                if config.LLM_PRIMARY_MODEL in available:
                    self._selected_model = config.LLM_PRIMARY_MODEL
                elif config.LLM_FALLBACK_MODEL in available:
                    self._selected_model = config.LLM_FALLBACK_MODEL
            except Exception:
                self._selected_model = config.LLM_PRIMARY_MODEL
        return self._client

    def _match_destination(self, text_lower: str) -> str | None:
        for alias, node_id in self._alias_index:
            # Word-boundary match for ASCII aliases; substring match for Kannada script
            if alias.isascii():
                if re.search(rf"\b{re.escape(alias)}\b", text_lower):
                    return node_id
            elif alias in text_lower:
                return node_id
        return None

    def _is_pii_or_unsafe(self, text: str, text_lower: str) -> bool:
        if any(pat.search(text) for pat in _PII_PATTERNS):
            return True
        words = set(re.findall(r"[a-z]+", text_lower))
        return bool(words & _UNSAFE_KEYWORDS)

    def _tier0_local(
        self,
        user_text: str,
        current_node: str,
        current_heading: float,
        awaiting_escort_confirm: bool,
        awaiting_info_offer: bool = False,
    ) -> dict[str, Any] | None:
        text_lower = user_text.strip().lower()
        if not text_lower:
            return {
                "intent": "unsafe_or_unknown",
                "destination": None,
                "english_reply": "Please ask about a JNNCE block like New CSE, IDEA Lab, Library, or Admin Block.",
                "kannada_reply": "ದಯವಿಟ್ಟು ಹೊಸ ಸಿಎಸ್‌ಇ, ಐಡಿಯಾ ಲ್ಯಾಬ್, ಗ್ರಂಥಾಲಯ ಅಥವಾ ಅಡ್ಮಿನ್ ಬ್ಲಾಕ್ ಬಗ್ಗೆ ಕೇಳಿ.",
                "privacy_blocked": False,
            }

        if self._is_pii_or_unsafe(user_text, text_lower):
            return {
                "intent": "unsafe_or_unknown",
                "destination": None,
                "english_reply": "Sorry, I cannot process personal details or that request.",
                "kannada_reply": "ಕ್ಷಮಿಸಿ, ನಾನು ವೈಯಕ್ತಿಕ ಮಾಹಿತಿ ಅಥವಾ ಈ ವಿನಂತಿಯನ್ನು ಪ್ರಕ್ರಿಯೆಗೊಳಿಸಲು ಸಾಧ್ಯವಿಲ್ಲ.",
                "privacy_blocked": True,
            }

        # Check explicit yes/no (especially when awaiting escort confirmation)
        is_confirm = any(kw in text_lower for kw in _CONFIRM_KEYWORDS)
        is_decline = any(
            (re.search(rf"\b{re.escape(kw)}\b", text_lower) if kw.isascii() else kw in text_lower)
            for kw in _DECLINE_KEYWORDS
        )

        target_node = self._match_destination(text_lower)
        is_faq_info = any(
            (re.search(rf"\b{re.escape(kw)}\b", text_lower) if kw.isascii() else kw in text_lower)
            for kw in _INFO_FAQ_KEYWORDS
        )
        if is_faq_info:
            return {
                "intent": "ask_info",
                "destination": target_node,
                "english_reply": "Here is the visitor information.",
                "kannada_reply": "ಇಲ್ಲಿ ಸಂದರ್ಶಕರ ಮಾಹಿತಿ ಇದೆ.",
                "privacy_blocked": False,
            }

        if target_node is not None:
            if target_node == current_node:
                label = self.navigator.nodes[target_node]["label"]
                kn_label = self.navigator.nodes[target_node].get("kannada_label", label)
                return {
                    "intent": "ask_location",
                    "destination": target_node,
                    "english_reply": _word_limit(f"You are already at {label}."),
                    "kannada_reply": f"ನೀವು ಈಗಾಗಲೇ {kn_label} ಬಳಿ ಇದ್ದೀರಿ.",
                    "privacy_blocked": False,
                }

            route = self.navigator.build_route(
                start_node=current_node,
                target_node=target_node,
                current_heading=current_heading,
            )
            en_reply = _word_limit(
                f"{route.english_directions} Would you like me to escort you?",
                max_words=24,
            )
            kn_reply = (
                f"{route.kannada_directions} ನಾನು ನಿಮ್ಮನ್ನು ಅಲ್ಲಿಗೆ ಕರೆದುಕೊಂಡು ಹೋಗಲಾ?"
            )
            return {
                "intent": "ask_location",
                "destination": target_node,
                "english_reply": en_reply,
                "kannada_reply": kn_reply,
                "privacy_blocked": False,
            }

        if is_confirm and not is_decline:
            if awaiting_info_offer:
                intent = "accept_info"
            elif awaiting_escort_confirm:
                intent = "confirm_escort"
            else:
                intent = "chat_yes"
            return {
                "intent": intent,
                "destination": None,
                "english_reply": "Great, please follow me.",
                "kannada_reply": "ಸರಿ, ದಯವಿಟ್ಟು ನನ್ನನ್ನು ಅನುಸರಿಸಿ.",
                "privacy_blocked": False,
            }

        if is_decline and not is_confirm:
            if awaiting_info_offer:
                intent = "decline_info"
                en_msg = "Okay, let's continue walking."
                kn_msg = "ಸರಿ, ನಾವು ಮುಂದೆ ನಡೆಯೋಣ."
            elif awaiting_escort_confirm:
                intent = "decline_escort"
                en_msg = "Okay, let me know if you need directions later."
                kn_msg = "ಸರಿ, ನಿಮಗೆ ದಾರಿ ಬೇಕಾದರೆ ಮತ್ತೆ ಕೇಳಿ."
            else:
                intent = "chat_no"
                en_msg = "Okay, let me know if you need directions later."
                kn_msg = "ಸರಿ, ನಿಮಗೆ ದಾರಿ ಬೇಕಾದರೆ ಮತ್ತೆ ಕೇಳಿ."
            return {
                "intent": intent,
                "destination": None,
                "english_reply": en_msg,
                "kannada_reply": kn_msg,
                "privacy_blocked": False,
            }

        return None

    def _build_system_instructions(
        self,
        current_node: str,
        awaiting_escort_confirm: bool,
        awaiting_info_offer: bool = False,
    ) -> str:
        nodes_summary = ", ".join(
            f"{nid} ({info['label']})" for nid, info in self.navigator.nodes.items()
        )
        return (
            "You are Marga-Darshi, a polite campus guide robot at JNNCE Shivamogga. "
            f"Current node: {current_node}. Awaiting escort confirmation: {awaiting_escort_confirm}. "
            f"Awaiting visitor info offer response: {awaiting_info_offer}. "
            f"Valid destinations: {nodes_summary}. "
            "PRIVACY RULE: Never ask for or repeat personal data (names, phone numbers, USN, age). "
            "Keep english_reply under 20 words. "
            "Respond ONLY with valid JSON matching this schema: "
            '{"intent":"ask_location|confirm_escort|decline_escort|accept_info|decline_info|chat_yes|chat_no|unsafe_or_unknown",'
            '"destination":"<node_id or null>",'
            '"english_reply":"<short English reply>",'
            '"kannada_reply":"<short Kannada reply>"}'
        )

    def _tier2_adaption(
        self,
        user_text: str,
        current_node: str,
        awaiting_escort_confirm: bool,
        awaiting_info_offer: bool = False,
    ) -> tuple[dict[str, Any], str]:
        client = self._ensure_client()
        if client is None:
            return self._offline_fallback(), (
                "tier2_mock" if self.mock_llm else "tier2_fallback"
            )

        instructions = self._build_system_instructions(
            current_node, awaiting_escort_confirm, awaiting_info_offer
        )
        try:
            response = client.responses.create(
                model=self._selected_model,
                instructions=instructions,
                input=user_text,
                max_output_tokens=config.LLM_MAX_TOKENS,
                temperature=0.2,
                timeout=config.LLM_TIMEOUT_S,
            )
            raw_output = getattr(response, "output_text", "") or ""
            parsed = _extract_json_block(raw_output)

            intent = parsed.get("intent", "unsafe_or_unknown")
            if intent not in VALID_INTENTS:
                intent = "unsafe_or_unknown"

            dest = parsed.get("destination")
            if dest not in self.navigator.nodes:
                dest = None

            en_reply = _word_limit(
                str(parsed.get("english_reply", "")).strip()
                or "How can I help you navigate JNNCE today?"
            )
            kn_reply = (
                str(parsed.get("kannada_reply", "")).strip()
                or "ಜೆಎನ್‌ಎನ್‌ಸಿಇ ಕ್ಯಾಂಪಸ್‌ನಲ್ಲಿ ನಿಮಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡಲಿ?"
            )
            return {
                "intent": intent,
                "destination": dest,
                "english_reply": en_reply,
                "kannada_reply": kn_reply,
                "privacy_blocked": False,
            }, "tier2_adaption"
        except Exception:
            return self._offline_fallback(), "tier2_fallback"

    def _offline_fallback(self) -> dict[str, Any]:
        return {
            "intent": "unsafe_or_unknown",
            "destination": None,
            "english_reply": "I can guide you to Gate 2, Admin Block, Library, New CSE, IDEA Lab, or EC/IS Block.",
            "kannada_reply": "ನಾನು ಗೇಟ್ 2, ಅಡ್ಮಿನ್ ಬ್ಲಾಕ್, ಗ್ರಂಥಾಲಯ, ಹೊಸ ಸಿಎಸ್‌ಇ, ಐಡಿಯಾ ಲ್ಯಾಬ್ ಅಥವಾ ಇಸಿ/ಐಎಸ್ ಬ್ಲಾಕ್‌ಗೆ ದಾರಿ ತೋರಿಸಬಲ್ಲೆ.",
            "privacy_blocked": False,
        }

    def understand(
        self,
        user_text: str,
        current_node: str = config.START_NODE,
        current_heading: float = config.START_HEADING_DEG,
        awaiting_escort_confirm: bool = False,
        awaiting_info_offer: bool = False,
    ) -> dict[str, Any]:
        """Process visitor query through Tier 0 -> Tier 1 -> Tier 2 pipeline."""
        t0 = time.perf_counter()

        # Tier 0: Local Fast-Path (0 tokens)
        local_res = self._tier0_local(
            user_text=user_text,
            current_node=current_node,
            current_heading=current_heading,
            awaiting_escort_confirm=awaiting_escort_confirm,
            awaiting_info_offer=awaiting_info_offer,
        )
        if local_res is not None:
            local_res["source"] = "tier0_local"
            local_res["latency_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
            return local_res

        # Tier 1: In-Memory Query Cache (0 tokens)
        cache_key = (user_text.strip().lower(), current_node, awaiting_escort_confirm, awaiting_info_offer)
        if cache_key in self._cache:
            cached = dict(self._cache[cache_key])
            cached["source"] = "tier1_cache"
            cached["latency_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
            return cached

        # Tier 2: Adaption AI (or Mock / Offline Fallback)
        res, source = self._tier2_adaption(
            user_text=user_text,
            current_node=current_node,
            awaiting_escort_confirm=awaiting_escort_confirm,
            awaiting_info_offer=awaiting_info_offer,
        )
        res["source"] = source
        res["latency_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)

        if source == "tier2_adaption":
            self._cache[cache_key] = dict(res)

        return res
