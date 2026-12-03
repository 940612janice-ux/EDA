import sys, re

text = sys.stdin.read()
text = text.replace('BCHD010', 'HP1').replace('BCHD011', 'HP2')
sys.stdout.write(text)