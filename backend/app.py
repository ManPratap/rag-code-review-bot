"""
Convenience runner: `python app.py` starts the server without needing
to remember the uvicorn module path.

Note: this file is named app.py in the same directory as the app/
package on purpose (matches the intended project layout), but that
means `uvicorn app:app` does NOT work — Python resolves the import
`app` to the app/ package, not this file, so uvicorn would look for
an `app` attribute inside app/__init__.py and fail. Use one of:

    python app.py                     (runs this script directly)
    uvicorn app.main:app --reload     (points at the real FastAPI instance)

Do not rename this to avoid the collision unless you also update the
run commands below and in the README.
"""

import uvicorn
from app.core.config import settings

if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.port, reload=True)
