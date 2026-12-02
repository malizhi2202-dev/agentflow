"""Anonymous deployment configuration containing client-safe capabilities only."""
from fastapi import APIRouter

import config

router = APIRouter(tags=["public-config"])


@router.get("/api/config")
def public_config():
    """Expose safe public deployment flags and optional client SDK settings."""
    anonymous_user_directory = config.DEPLOY_MODE == "localhost"
    workspace_creation = not config.DISABLE_WORKSPACE_CREATION
    analytics_key = config.POSTHOG_API_KEY if not config.ANALYTICS_DISABLED else ""
    analytics_host = config.POSTHOG_HOST if analytics_key else ""
    if analytics_host and not analytics_host.startswith(("https://", "http://")):
        analytics_key = ""
        analytics_host = ""
    return {
        "allow_signup": False,
        "workspace_creation_disabled": not workspace_creation,
        "cdn_domain": "",
        "posthog_key": analytics_key,
        "posthog_host": analytics_host,
        "analytics_environment": config.ANALYTICS_ENVIRONMENT if analytics_key else "",
        # Project resource saves enforce the worktree runtime-capability gate.
        # Independently deployed clients can safely detect this server contract.
        "local_worktree_supported": True,
        "feature_flags": {
            "password_login": True,
            "anonymous_user_directory": anonymous_user_directory,
            "workspace_creation": workspace_creation,
        },
    }
