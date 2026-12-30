import assert from "node:assert/strict";
import test from "node:test";

import {
  collapseWhitespace, companyLabel, descriptionBody, displayTitle, expandLocation, groupKey, htmlToText, jobType, linkLabel, summarize,
} from "./job-display.js";

test("job types follow the documented order", () => {
  const type = (title, employment_type = null) => jobType({ title, employment_type });
  assert.equal(type("PhD internship day", "event"), "Event");
  assert.equal(type("Prédiction de branchement", "intern"), "Internship");
  assert.equal(type("Software Engineer\n      Internship, May-August"), "Internship");
  assert.equal(type("Stage de recherche"), "Internship");
  assert.equal(type("PhD internship"), "Internship");
  assert.equal(type("International Sales"), "Job");
  for (const title of ["PhD in types", "[Postdoc] Verification", "Post-Doctoral Fellow", "Doctorant en preuve"]) {
    assert.equal(type(title), "Research");
  }
  assert.equal(type("Compiler Engineer", "full-time"), "Job");
});

// A minimal page tree. The real DOMParser is exercised in the browser.
function node(tag, ...children) {
  const self = {
    tag,
    children,
    append: (child) => self.children.push(child),
    get textContent() {
      return self.children.map((child) => child.textContent ?? child).join("");
    },
    querySelectorAll(selector) {
      const tags = selector.split(", ");
      return self.children.flatMap((child) => (child.tag
        ? [...(tags.includes(child.tag) ? [child] : []), ...child.querySelectorAll(selector)]
        : []));
    },
  };
  for (const child of children) if (child.tag) child.remove = () => self.children.splice(self.children.indexOf(child), 1);
  return self;
}

test("descriptions become text without scripts or joined words", () => {
  const body = node("body",
    node("p", "Write ", node("b", "OCaml")), node("script", "alert(1)"), node("style", "p{}"), node("p", "in\n  Paris"));
  const page = { body, querySelectorAll: body.querySelectorAll };
  let parsed;
  assert.equal(htmlToText("<p>…", (html) => { parsed = html; return page; }), "Write OCaml in Paris");
  assert.equal(parsed, "<p>…");
  htmlToText('<p class="a" style="clear: both">Set style = plain</p>', (html) => { parsed = html; return page; });
  assert.equal(parsed, '<p class="a" data-style="clear: both">Set style = plain</p>');
});

test("summaries stop at a word boundary within 200 characters", () => {
  assert.equal(summarize("Short text"), "Short text");
  const words = summarize("compiler ".repeat(50).trim());
  assert.ok(words.length <= 200);
  assert.match(words, /compiler…$/);
  assert.equal(summarize("x".repeat(300)).length, 200);
});

test("office codes are expanded and other places are kept", () => {
  assert.equal(expandLocation("NYC"), "New York");
  assert.equal(expandLocation("LDN; HKG; SGP"), "London; Hong Kong; Singapore");
  assert.equal(expandLocation("Paris,\n France"), "Paris, France");
  assert.equal(expandLocation(null), "");
});

test("labels use readable names and the real link destination", () => {
  assert.equal(companyLabel({ company: null, source: "OCaml Discuss Jobs" }), "Posted on OCaml Discuss");
  assert.equal(companyLabel({ company: "LexiFi", source: "OCaml.org jobs" }), "LexiFi");
  assert.equal(companyLabel({ company: "Distru (https://www.distru.com)" }), "Distru");
  assert.equal(companyLabel({ company: "Zoo -- https://zoo.dev/ -- Los Angeles" }), "Zoo");
  assert.equal(linkLabel({ company: "Jane Street" }, "https://www.janestreet.com/1"), "View at Jane Street");
  assert.equal(linkLabel({ company: null }, "https://discuss.ocaml.org/t/1"), "View on OCaml Discuss");
  assert.equal(linkLabel({ company: "Seeing Systems" }, "https://news.ycombinator.com/item?id=1"), "View on Hacker News");
  assert.equal(linkLabel({ company: null }, "https://www.tarides.com/jobs"), "View at tarides.com");
});

test("Hacker News titles show only the role", () => {
  const title = (value, company = "Seeing Systems", source = "HN Who's Hiring") => displayTitle({ title: value, company, source });
  const real = "Seeing Systems | Software Engineering Intern (OCaml) | London, UK | ONSITE | £2,500-£3,000/month";
  assert.equal(title(real), "Software Engineering Intern");
  assert.equal(title("Seeing Systems | REMOTE (UK) | Staff Engineer, Product Engineer | Full-time"), "Staff Engineer, Product Engineer");
  assert.equal(title("Seeing Systems | seeing.example | London, UK"), "Seeing Systems | seeing.example | London, UK");
  assert.equal(title("We hire OCaml engineers"), "We hire OCaml engineers");
  assert.equal(title(real, "Another Company"), real);
  assert.equal(title(real, null), real);
  assert.equal(title("Seeing Systems | "), "Seeing Systems |");
  assert.equal(title(real, "Seeing Systems", "Jane Street"), real);
});

test("a Hacker News description drops its first line only when it is the title", () => {
  const title = "Seeing Systems | Software Engineering Intern (OCaml) | London, UK | ONSITE | £2,500-£3,000/month";
  const body = (description, changes = {}) => descriptionBody({ source: "HN Who's Hiring", title, description, ...changes });
  const rest = "We build autonomous drones.\nMost of our code is OCaml.";
  assert.equal(body(`${title}\n${rest}`), rest);
  assert.equal(body(rest), rest);
  // A stored title cut at 150 characters is not the whole line.
  assert.equal(body(`${title} and more\n${rest}`), `${title} and more\n${rest}`);
  assert.equal(body(`${title}\n${rest}`, { source: "Jane Street" }), `${title}\n${rest}`);
  assert.equal(body(null), "");
});

test("grouping compares company and normalised title", () => {
  const key = (id, company, title) => groupKey({ id, company, title });
  assert.equal(key(1, "Jane Street", "Tools & Compilers\n  Internship"), key(2, "jane street", "Tools and Compilers Internship"));
  assert.notEqual(key(1, "Jane Street", "Engineer"), key(2, "Tarides", "Engineer"));
  assert.notEqual(key(1, null, "Engineer"), key(2, null, "Engineer"));
  assert.equal(collapseWhitespace(" a \n b "), "a b");
});
