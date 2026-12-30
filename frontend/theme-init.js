(() => {
  try {
    const saved = localStorage.getItem('lex_color_scheme');
    const meta = document.querySelector('meta[name="color-scheme"]');
    if (meta && (saved === 'light' || saved === 'dark')) {
      meta.content = saved;
    }
    if (localStorage.getItem('lex_reading') === '1') {
      document.documentElement.dataset.reading = 'true';
    }
    const lang = localStorage.getItem('lex_lang');
    if (lang === 'en' || lang === 'pa' || lang === 'hi') {
      document.documentElement.lang = lang;
    }
  } catch (_) {}
})();
