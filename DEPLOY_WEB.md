# Web Deployment (GitHub Pages)

1. Create a new GitHub repository and push this project.
2. In GitHub repo settings, open **Pages**.
3. Under **Build and deployment**, set **Source** to **GitHub Actions**.
4. Push to `main` (or run workflow manually in Actions tab).
5. Wait for workflow `Deploy Web Game` to complete.
6. Open the Pages URL shown by the deploy job.

Notes:
- The workflow builds a WebAssembly version using `pygbag`.
- Game icon image is copied as `favicon.png` in the web output.
- Desktop `.exe` build is separate and unaffected.
