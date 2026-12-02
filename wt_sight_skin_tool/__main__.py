try:
    from .app import main
except ImportError:
    from app import main


main()
