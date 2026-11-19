"""Small public error taxonomy. CLI messages never interpolate exception details."""
class DatasetError(ValueError):
    pass


class OutputError(ValueError):
    def __init__(self, *args, cleanup_incomplete: bool = False):
        super().__init__(*args)
        self.cleanup_incomplete = cleanup_incomplete


class CacheError(ValueError):
    pass


class ConfigurationError(ValueError):
    pass
