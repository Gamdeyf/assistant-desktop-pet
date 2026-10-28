class ModelError(Exception):
    ERROR_CODE = 100

class ProgramError(Exception):
    ERROR_CODE = 200

class FileNotFound(ModelError):
    ERROR_CODE = 101

class KeyLack(ModelError):
    ERROR_CODE = 102