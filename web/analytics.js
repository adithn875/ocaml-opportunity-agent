export const MEASUREMENT_ID = "G-4C3GV7XD0W";
export const CHOICE_KEY = "ocaml-jobs-analytics";

/** Google Analytics, loaded only after the visitor accepts it. */
export function createAnalytics(page = window) {
  const { document } = page;
  let sessionChoice = null;
  let loaded = false;

  function choice() {
    try { return page.localStorage.getItem(CHOICE_KEY) || sessionChoice; } catch { return sessionChoice; }
  }

  function remember(value) {
    sessionChoice = value;
    try { page.localStorage.setItem(CHOICE_KEY, value); } catch {
      // Without storage the choice lasts until the page is closed.
    }
  }

  function load() {
    page[`ga-disable-${MEASUREMENT_ID}`] = false;
    if (loaded) return;
    loaded = true;
    page.dataLayer = page.dataLayer || [];
    // Google's tag requires the arguments object itself, not an array.
    page.gtag = function gtag() { page.dataLayer.push(arguments); };
    page.gtag("js", new Date());
    page.gtag("config", MEASUREMENT_ID);
    const script = document.createElement("script");
    script.async = true;
    script.src = `https://www.googletagmanager.com/gtag/js?id=${MEASUREMENT_ID}`;
    document.head.append(script);
  }

  function removeCookies() {
    const host = page.location.hostname;
    for (const cookie of document.cookie.split(";")) {
      const name = cookie.split("=")[0].trim();
      if (!name.startsWith("_ga")) continue;
      for (const domain of ["", `; domain=${host}`]) {
        document.cookie = `${name}=; path=/; max-age=0${domain}`;
      }
    }
  }

  return {
    choice,
    load,
    accept() { remember("accepted"); },
    decline() {
      remember("declined");
      page[`ga-disable-${MEASUREMENT_ID}`] = true;
      removeCookies();
    },
  };
}

function choiceButtons(analytics, onChoice) {
  return [["Accept", analytics.accept], ["Decline", analytics.decline]].map(([text, choose]) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = text;
    button.addEventListener("click", () => { choose(); onChoice(); });
    return button;
  });
}

function showBanner(analytics) {
  const banner = document.createElement("section");
  banner.className = "consent";
  banner.setAttribute("aria-label", "Analytics choice");
  const text = document.createElement("p");
  const link = document.createElement("a");
  link.href = "privacy.html";
  link.textContent = "Privacy";
  text.append("May we use Google Analytics cookies to count visits? ", link);
  banner.append(text, ...choiceButtons(analytics, () => {
    banner.remove();
    if (analytics.choice() === "accepted") analytics.load();
  }));
  document.body.append(banner);
}

function showSettings(container, analytics) {
  const status = document.createElement("p");
  status.setAttribute("role", "status");
  const update = () => {
    status.textContent = analytics.choice() === "accepted"
      ? "Analytics is on. You accepted it."
      : `Analytics is off. ${analytics.choice() ? "You declined it." : "You have not chosen yet."}`;
  };
  update();
  container.append(status, ...choiceButtons(analytics, update));
}

if (typeof document !== "undefined") {
  const analytics = createAnalytics();
  const settings = document.querySelector("#analytics-settings");
  if (settings) showSettings(settings, analytics);
  else if (analytics.choice() === "accepted") analytics.load();
  else if (!analytics.choice()) showBanner(analytics);
}
