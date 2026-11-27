import json,sys
b=json.load(open(sys.argv[1]))["baseline_metrics"]
print(json.dumps(b).replace(chr(34),chr(92)+chr(34)))
