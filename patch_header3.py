import sys

with open('templates/base.html', 'r') as f:
    content = f.read()

target = """                    <div class="flex items-baseline gap-2 md:gap-4 text-stone-900 dark:text-stone-100">
                        <span class="font-versailles text-3xl md:text-5xl tracking-widest">the</span>
                        <span class="font-jupiter text-[5rem] md:text-[9rem] -mx-2 md:-mx-4 leading-none">Slim</span>
                        <span class="font-versailles text-4xl md:text-[4.5rem] tracking-widest">FATTY</span>
                    </div>"""

replacement = """                    <div class="flex items-center text-stone-900 dark:text-stone-100 relative">
                        <span class="font-versailles text-3xl md:text-5xl tracking-widest mr-2 md:mr-3 relative top-3 md:top-6 z-10">the</span>
                        <span class="font-jupiter text-[8rem] md:text-[14rem] leading-[0.6] md:leading-[0.5] -mx-4 md:-mx-8 z-20">Slim</span>
                        <span class="font-versailles text-4xl md:text-[4.5rem] tracking-widest ml-2 md:ml-4 relative top-3 md:top-6 z-10">FATTY</span>
                    </div>"""

if target in content:
    content = content.replace(target, replacement)
    with open('templates/base.html', 'w') as f:
        f.write(content)
    print("Patched successfully")
else:
    print("Target not found")
