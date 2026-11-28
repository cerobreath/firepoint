export const THEME_STORAGE_KEY = "es-theme"

export const COLOR_SCHEME_QUERY = "(prefers-color-scheme: dark)"

export const THEME_BOOTSTRAP_SCRIPT = `(function(){try{var stored=localStorage.getItem(${JSON.stringify(THEME_STORAGE_KEY)});var dark=stored==="dark"||(stored!=="light"&&window.matchMedia(${JSON.stringify(COLOR_SCHEME_QUERY)}).matches);document.documentElement.classList.add(dark?"dark":"light")}catch(error){document.documentElement.classList.add("dark")}})()`
