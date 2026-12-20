import assert from "node:assert/strict";

// Use this after opening /commercial or clicking logout. Both fields are controlled
// and logout retains the prior username. Never persist or log the submitted body.
export async function signInFromForm(page, username, password) {
  const input = 'input[autocomplete="username"]';
  await page.waitForFunction(
    (selector) => {
      const field = document.querySelector(selector);
      return (
        field &&
        Object.keys(field).some((key) => key.startsWith("__reactProps$"))
      );
    },
    {},
    input,
  );
  for (const [selector, value] of [
    [input, username],
    ["input[type=password]", password],
  ]) {
    await page.$eval(
      selector,
      (el, v) => {
        Object.getOwnPropertyDescriptor(
          HTMLInputElement.prototype,
          "value",
        ).set.call(el, v);
        el.dispatchEvent(new Event("input", { bubbles: true }));
      },
      value,
    );
  }
  const signed = page.waitForResponse(
    (r) =>
      r.request().method() === "POST" &&
      new URL(r.url()).pathname.endsWith("/commercial/auth/login"),
  );
  const submit = await page.waitForFunction(() =>
    [...document.querySelectorAll("button")].find(
      (b) => ["登录", "Sign in"].includes(b.textContent.trim()) && b.offsetHeight && !b.disabled,
    ),
  );
  await submit.asElement().click();
  await submit.dispose();
  const response = await signed;
  const body = JSON.parse(response.request().postData());
  assert(
    body.username === username && body.password === password,
    "Submitted credentials differed from the selected synthetic account",
  );
  assert.equal(response.status(), 200, "Synthetic login for " + username);
}
