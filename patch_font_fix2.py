import sys

with open('templates/base.html', 'r') as f:
    content = f.read()

target = """                    <div class="flex items-center text-stone-900 dark:text-stone-100">
                        <span class="font-versailles text-2xl md:text-3xl tracking-widest relative z-20 mr-1">the</span>
                        <span class="font-jupiter text-[4.5rem] md:text-[6rem] leading-none -mx-2 md:-mx-3 relative z-10 translate-y-1 md:translate-y-2">Slim</span>
                        <span class="font-versailles text-3xl md:text-4xl tracking-widest relative z-20 ml-1">FATTY</span>
                    </div>"""

replacement = """                    <div class="flex items-center text-stone-900 dark:text-stone-100">
                        <span class="font-versailles text-xl md:text-3xl tracking-widest relative z-20 mr-1">the</span>
                        <span class="font-jupiter text-[4.5rem] md:text-[6rem] leading-none -mx-2 md:-mx-3 relative z-10 translate-y-1 md:translate-y-2">Slim</span>
                        <span class="font-versailles text-3xl md:text-4xl tracking-widest relative z-20 ml-1">FATTY</span>
                    </div>"""

if target in content:
    content = content.replace(target, replacement)
    with open('templates/base.html', 'w') as f:
        f.write(content)
    print("Patched successfully")
else:
    print("Target not found")
