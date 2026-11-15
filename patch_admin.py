import sys

with open('accounts/admin.py', 'r') as f:
    lines = f.readlines()

new_lines = []
for line in lines:
    new_lines.append(line)
    if "list_display = ['email', 'username',]" in line:
        new_lines.append("\n    add_fieldsets = (\n        (\n            None,\n            {\n                \"classes\": (\"wide\",),\n                \"fields\": (\"username\", \"email\", \"password1\", \"password2\"),\n            },\n        ),\n    )\n")

with open('accounts/admin.py', 'w') as f:
    f.writelines(new_lines)
print("Patched successfully")
