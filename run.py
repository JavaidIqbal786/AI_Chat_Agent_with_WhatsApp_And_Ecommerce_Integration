"""Application entry point."""

from app import create_app
from config import Config

app = create_app()

if __name__ == '__main__':
    print("=" * 60)
    print("  AI Chat Agent")
    print("  Starting development server...")
    print(f"  URL: http://localhost:{Config.PORT}")
    print(f"  Environment: {Config.FLASK_ENV}")
    print(f"  Debug: {Config.DEBUG}")
    print("=" * 60)

    app.run(
        host=Config.HOST,
        port=Config.PORT,
        debug=Config.DEBUG
    )
