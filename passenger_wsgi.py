"""cPanel/Passenger entry point for the KAANIX Cloud POS web application."""

from app.web_app import create_web_app


application = create_web_app()
