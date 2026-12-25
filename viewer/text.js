/**
 * Which language the map speaks: the one its page declares in `<html lang>`.
 *
 * Every language is in the one bundle. To add one, write its `text.<code>.js` beside
 * text.en.js, with the same entries, import it here and add it to LANGUAGES.
 */
import en from './text.en.js';
import es from './text.es.js';

/** Every language we have, by its code. text.test.js checks each one against English. */
export const LANGUAGES = {en, es};

/** The language to use for a page's `lang` ("en", "en-GB"): English when we lack it. */
export function languageOf(lang) {
  const code = String(lang ?? '').toLowerCase().split('-')[0];
  return Object.prototype.hasOwnProperty.call(LANGUAGES, code) ? code : 'en';
}

/** The texts of a language that `languageOf` returned. */
export const textsOf = (language) => LANGUAGES[language];
