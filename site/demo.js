const trigger = document.querySelector("#play-demo");
const label = document.querySelector("#demo-label");
const sample = document.querySelector("#sample");
const dot = document.querySelector("#demo-dot");
const kind = document.querySelector("#sample-kind");
const examples = [
  ["English · Team chat", "Would you mind sending the API report by EOD?"],
  ["English · Quick note", "Try a shorter welcome screen with one clear next step."],
  ["English · Email", "Hi Jyoti, thanks for the feedback. I’ll send the revised draft tomorrow."],
];
let nextExample = 0;

trigger.addEventListener("click", () => {
  trigger.disabled = true;
  trigger.setAttribute("aria-busy", "true");
  label.textContent = "Loading sample…";
  sample.textContent = "";
  dot.classList.add("motion-safe:animate-pulse");
  setTimeout(() => {
    const [category, transcript] = examples[nextExample];
    nextExample = (nextExample + 1) % examples.length;
    kind.textContent = category;
    sample.textContent = transcript;
    label.textContent = "Next sample";
    dot.classList.remove("motion-safe:animate-pulse");
    trigger.disabled = false;
    trigger.removeAttribute("aria-busy");
  }, 850);
});
