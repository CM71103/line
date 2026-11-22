// Hands-free listening only ACTS on speech meant for Unequal. Everything else (a video script you are recording, a
// conversation in the room, a TV) is ignored: it is not answered and not saved to the chat.
//   addressed:  the sentence starts with the assistant's name ("Hey Friday, ...", "Unequal, ..."), in English, Telugu or Hindi
//   follow-up:  within FOLLOW_UP_S of its last answer, you can keep talking without the name
export const FOLLOW_UP_S = 25;
const NAME = /(friday|unequal|\bun equal\b|ఫ్రైడే|ఫ్రైడే|అన్ ఈక్వల్|अनइक्वल|फ्राइडे|फ्राईडे|फ्रायडे)/i;

export function addressed(text, lastExchangeMs = 0) {
  const t = (text || "").trim();
  if (!t) return false;
  const head = t.split(/\s+/).slice(0, 6).join(" ");          // the name must be at the start, not buried in a long sentence
  if (NAME.test(head)) return true;
  return Date.now() - lastExchangeMs < FOLLOW_UP_S * 1000;     // a follow-up to what it just said
}
