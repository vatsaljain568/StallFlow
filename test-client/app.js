const checks = { live: "/api/v1/health/live", ready: "/api/v1/health/ready" };

async function check() {
  const detail = [];
  for (const [id, path] of Object.entries(checks)) {
    const output = document.getElementById(id);
    output.textContent = "checking";
    try {
      const response = await fetch(path, { cache: "no-store" });
      output.textContent = response.ok ? "OK" : `failed (${response.status})`;
      detail.push(`GET ${path} -> ${response.status} ${await response.text()}`);
    } catch {
      output.textContent = "unreachable";
      detail.push(`GET ${path} -> no response`);
    }
  }
  document.getElementById("detail").textContent = detail.join("\n");
}

document.getElementById("check").addEventListener("click", check);
check();
