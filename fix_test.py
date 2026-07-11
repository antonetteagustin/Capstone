with open('test_empirical.py', 'r') as f:
    code = f.read().replace("phase='shs'", "phase='all'")
with open('test_empirical.py', 'w') as f:
    f.write(code)
