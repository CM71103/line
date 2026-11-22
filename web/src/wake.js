// Hands-free listening only ACTS on speech meant for Unequal. Everything else (a video script you are recording, a
// conversation in the room, a TV) is ignored: it is not answered and not saved to the chat.
//   addressed:  the sentence starts with the assistant's name ("Hey Friday, ...", "Unequal, ..."), in English, Telugu or Hindi
//   follow-up:  within FOLLOW_UP_S of its last answer, you can keep talking without the name
export const FOLLOW_UP_S = 25;
// A real wake phrase: a greeting plus the name ("Hey Friday", "OK Unequal", "హే ఫ్రైడే"), or the name right before a comma
// ("Friday, open YouTube"). Talking ABOUT Unequal ("Unequal is a product...") or saying the name inside a sentence does not count.
const NAMES = "friday|unequal|un equal|ఫ్రైడే|అన్ ఈక్వల్|అనిక్వల్|फ्राइडे|फ्राईडे|अनइक्वल";
const GREET = "hey|hi|hello|ok|okay|yo|hai|హే|హాయ్|ఓకే|హలో|हे|हाय|ओके";
const WAKE = new RegExp(String.raw`^\s*(?:(?:${GREET})[\s,.!-]*(?:${NAMES})(?![\p{L}\p{M}])|(?:friday|unequal|ఫ్రైడే|फ्राइडे)\s*,)`, "iu");

export function addressed(text, lastExchangeMs = 0) {
  const t = (text || "").trim();
  if (!t) return false;
  if (WAKE.test(t)) return true;                                // must be at the very start of the sentence
  return Date.now() - lastExchangeMs < FOLLOW_UP_S * 1000;     // a follow-up to what it just said
}
