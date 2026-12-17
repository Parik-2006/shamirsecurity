# 🛡️ ShamirSecurity: Multi-Part Cryptographic Sharding

> **A High-Entropy Threshold Cryptography Engine.** > *Main Experiential Learning (EL) | 3rd Semester | RV College of Engineering*

---

## 📖 Project Objective

In modern cybersecurity, the **"Single Point of Failure"** is the greatest risk to sensitive data. If a master key is stolen, the entire system is compromised. Traditional encryption often relies on a single entity holding the "keys to the kingdom."

**The Solution:** This project implements **Shamir's Secret Sharing (SSS)**. It allows a secret (like a password or a private key) to be divided into $N$ unique parts (shares). The original secret can only be reconstructed when a minimum threshold $T$ of shares are combined.

* **Fault Tolerance:** Losing a few shares doesn't result in data loss.
* **Information-Theoretic Security:** An attacker with $T-1$ shares has zero knowledge of the secret.
* **Mathematical Integrity:** Based on polynomial interpolation over Finite Fields.

---

## ⚙️ The Core Technologies

The engine secures data through three sophisticated layers of algebraic cryptography:

### **1. Polynomial Generation (The Anchor)**

The system treats the secret as the constant term ($a_0$) of a random polynomial of degree $T-1$.


$$f(x) = S + a_1x + a_2x^2 + \dots + a_{T-1}x^{T-1}$$


By generating random coefficients for $a_1 \dots a_{T-1}$, the system ensures that the secret is hidden within a unique mathematical function.

### **2. Finite Field Arithmetic (Galois Fields)**

To prevent "approximation attacks" and ensure precision with large numbers, the system operates within a **Finite Field (GF($P$))**.

* **The Theory:** All calculations are performed modulo a large Prime number.
* **The Benefit:** This ensures coordinates remain integers and the secret space is uniformly distributed, making brute-force attacks mathematically impossible.

### **3. Lagrange Interpolation (The Reconstructor)**

To recover the secret, the engine utilizes the **Lagrange Basis Polynomial**.

* **The Process:** Given $T$ points $(x, y)$, the system reconstructs the original polynomial to find the $y$-intercept ($x=0$).
* **Complexity:** This allows for $O(T^2)$ reconstruction time, providing near-instant access for authorized users.

---

## 🌍 Real-World Scenarios

| Scenario | The Challenge | The Solution |
| --- | --- | --- |
| **🔑 Digital Vaults** | Protecting a Master Root Key. | **Threshold Logic:** Distribute 3 shares; require any 2 to open the vault. |
| **🛰️ Nuclear/Military** | Preventing unauthorized launch. | **Multi-Sig Auth:** Multiple officers must provide shares simultaneously. |
| **☁️ Cloud Sharding** | Storing keys across different nodes. | **Distributed Storage:** Even if one node is breached, the secret is safe. |
| **🧬 Inheritance** | Passing assets to heirs. | **Partial Disclosure:** Shares only work when combined after a specific event. |

---

## 🛠️ Tech Stack

* **Frontend:** React 18 + Vite (single-page app), served by Vercel's CDN
* **Backend:** Python 3.12 + Flask, deployed as a Vercel Python Function (`api/index.py` → `backend/app.py`)
* **Database:** Supabase Postgres, reached only by the backend with a server-side key (RLS on, no public access)
* **Share storage:** share1 in the user's own Google Drive (`drive.file` scope), share2 in Supabase, share3 in a password-encrypted `local_share.enc` file the user keeps
* **Second factor:** TOTP (Google Authenticator), single-use codes
* **Math:** Shamir 2-of-3 over GF(2¹²⁷−1) with Lagrange interpolation, in Python

See [`docs/SECURITY.md`](docs/SECURITY.md) for the security model, [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md)
for deployment and rollback, and [`docs/CONTAINMENT.md`](docs/CONTAINMENT.md) for the database containment runbook.

### Guided help

First visits to the app's main flows show a short contextual guide. Use **Help** to replay a guide;
keyboard users can move with the arrow keys and dismiss it with Escape. Guides only store a page ID
and a completed/skipped preference in browser storage. They do not read form values, submit forms,
or perform account, vault, recovery, or security actions. See [`docs/TUTORIALS.md`](docs/TUTORIALS.md)
for the covered pages and accessibility behavior.

### Local development

```bash
py -3.12 -m venv backend/.venv
backend/.venv/Scripts/pip install -r backend/requirements.txt -r backend/requirements-dev.txt
cd backend && .venv/Scripts/python -m pytest        # isolated tests, no network
cd frontend && npm ci && npm run dev                # proxies /api to a local backend on :8080
```

---

## 👨‍🏫 Acknowledgments & Team

Developed as part of the **Main Experiential Learning (EL)** curriculum at **R V College of Engineering**.

### **Mentors**

* **Dr. Anitha Sandeep**, Assistant Professor, Dept. of Computer Science, RVCE.
* **Srinivas BK**, Assistant Professor, Dept. of Information Science, RVCE.

### **The Team**

* **Parikshith B B** (Lead Developer)
* **Ganesh Badiger**
* **Ved U**
* **VN Swamy**
* **Vivek**

---

## 🚀 Release & Deployment

**Status: release candidate, not yet live.** The patched application (React SPA + Flask on one
Vercel project) has passed CI and runs on a protected staging preview. `main` already contains
it, but the public URL [`https://shamirsecurity.vercel.app`](https://shamirsecurity.vercel.app)
still serves the previous application until the production configuration, backup verification
and release approval in [`docs/RELEASE.md`](docs/RELEASE.md) are complete. The old Render
services are being retired and are never a rollback target.

| Document | Contents |
|---|---|
| [`docs/RELEASE.md`](docs/RELEASE.md) | Current status, release gate, production checklists, deployment, smoke test, fix-forward, Render retirement |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | Architecture on Vercel, environment variables, staging isolation |
| [`docs/SECURITY.md`](docs/SECURITY.md) | Security model and remediation record |
| [`docs/CONTAINMENT.md`](docs/CONTAINMENT.md) | Database exposure containment and affected-user guidance |
| [`docs/TESTING.md`](docs/TESTING.md) | What the automated tests cover, real vs. mocked, and what still needs a browser |

---

### 📄 License

Educational Research Purpose - RVCE CSE/ISE 2026.

### 🤝 Contributing

This project is open for viewing. **Direct changes are restricted.**
Found a bug? Please [Open a New Issue](https://github.com/Parik-2006/shamirsecurity/issues).

