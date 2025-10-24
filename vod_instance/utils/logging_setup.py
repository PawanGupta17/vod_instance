import logging
import os

def setup_logger(name=None, log_file='project.log', level=logging.INFO):
    log_path = os.path.join(os.path.dirname(__file__), '..', log_file)
    logger = logging.getLogger(name)
    logger.setLevel(level)
    if not logger.handlers:
        fh = logging.FileHandler(log_path, encoding='utf-8')
        formatter = logging.Formatter('%(asctime)s [%(levelname)s] %(name)s: %(message)s')
        fh.setFormatter(formatter)
        logger.addHandler(fh)
    return logger 