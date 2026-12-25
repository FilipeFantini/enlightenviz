class BuildError(Exception):
    """A problem the person running the build can fix. It names the file, the rule and the fix."""

    def __init__(self, where: str, problem: str, fix: str) -> None:
        super().__init__(f"{where}: {problem}\n  Fix: {fix}")
        self.where = where
        self.problem = problem
        self.fix = fix
