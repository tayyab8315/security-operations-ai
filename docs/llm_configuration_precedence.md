# LLM configuration precedence

The application reads the repository-root `.env` file, regardless of the working directory. Explicit values for `GEMINI_*`, `OPENROUTER_*`, and `LLM_*` settings in that file take priority over injected process environment values (including Codespaces secrets). Explicit constructor settings still take highest priority. If a field is absent from the file, the environment can supply it for deployments without a dotenv file. Set `GEMINI_API_KEY=` or `OPENROUTER_API_KEY=` explicitly to disable that provider even when its key is injected. An explicit empty fallback list disables those fallback models.

Database, authentication, and deployment settings retain ordinary environment-first precedence. Restart the backend after changing the file because settings are cached. Keep the file private and ignored by Git. Do not print or log real API keys.
