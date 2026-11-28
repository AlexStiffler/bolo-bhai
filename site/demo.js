const trigger = document.querySelector("#play-demo");
const label = document.querySelector("#demo-label");
const sample = document.querySelector("#sample");
const dot = document.querySelector("#demo-dot");
const kind = document.querySelector("#sample-kind");
const examples = [
  ["Hinglish · Team chat", "Hey, would you mind sending the API report by EOD?\nJab tak hum output review nahi kar lete, let’s put the slide deck on hold."],
  ["Hinglish · Quick note", "Welcome screen thodi shorter rakhte hain, with one clear next step."],
  ["Hinglish · Email", "Hi Jyoti, feedback ke liye thanks! Revised draft kal bhej dunga."],
];
let nextExample = 0;

const preview = document.querySelector("#preview");
const tilt = document.querySelector("#demo-tilt");
const motion = window.matchMedia("(hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)");

function resetTilt() {
  for (const property of ["--demo-x", "--demo-y", "--demo-pitch", "--demo-yaw"]) {
    tilt.style.removeProperty(property);
  }
}

preview.addEventListener("pointermove", (event) => {
  if (!motion.matches || event.pointerType !== "mouse") return;

  const bounds = preview.getBoundingClientRect();
  const x = (event.clientX - bounds.left) / bounds.width - 0.5;
  const y = (event.clientY - bounds.top) / bounds.height - 0.5;
  tilt.style.setProperty("--demo-x", `${x * 26}px`);
  tilt.style.setProperty("--demo-y", `${y * 18}px`);
  tilt.style.setProperty("--demo-pitch", `${y * -14}deg`);
  tilt.style.setProperty("--demo-yaw", `${x * 20}deg`);
});
preview.addEventListener("pointerleave", resetTilt);
motion.addEventListener("change", resetTilt);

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
