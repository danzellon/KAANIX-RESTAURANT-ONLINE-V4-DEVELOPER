"""KAANIX Restaurant Online application package."""


def create_app(*args, **kwargs):
    """Control Portal Flask entrypoint for the connected Restaurant web app."""
    from .web_app import create_web_app
    return create_web_app(*args, **kwargs)
