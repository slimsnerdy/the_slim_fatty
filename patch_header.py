import sys

with open('templates/base.html', 'r') as f:
    content = f.read()

target = """                    <div class="flex items-baseline gap-1.5 md:gap-3 text-stone-900 dark:text-stone-100">
                        <span class="font-versailles text-xl md:text-3xl tracking-widest">the</span>
                        <span class="font-jupiter text-5xl md:text-7xl">Slim</span>
                        <span class="font-versailles text-3xl md:text-5xl tracking-widest">FATTY</span>
                    </div>
                    <img src="{% static 'sentient_donut.png' %}" class="h-14 w-14 object-contain" alt="Logo Sentient Donut" data-pin-no-hover="true">"""

replacement = """                    <div class="flex items-baseline gap-2 md:gap-4 text-stone-900 dark:text-stone-100">
                        <span class="font-versailles text-3xl md:text-5xl tracking-widest">the</span>
                        <span class="font-jupiter text-[5rem] md:text-[9rem] -mx-2 md:-mx-4 leading-none">Slim</span>
                        <span class="font-versailles text-4xl md:text-[4.5rem] tracking-widest">FATTY</span>
                    </div>
                    <img src="{% static 'sentient_donut.png' %}" class="h-20 w-20 md:h-28 md:w-28 object-contain ml-2 md:ml-4" alt="Logo Sentient Donut" data-pin-no-hover="true">"""

if target in content:
    content = content.replace(target, replacement)
    with open('templates/base.html', 'w') as f:
        f.write(content)
    print("Patched successfully")
else:
    print("Target not found")
