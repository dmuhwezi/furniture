from django.db import migrations


DEMO_CATEGORIES = [
    ("Living", "living"),
    ("Seating", "seating"),
    ("Dining", "dining"),
    ("Lighting", "lighting"),
]

DEMO_PRODUCTS = [
    {
        "category": "seating",
        "name": "Cove Lounge Chair",
        "slug": "cove-lounge-chair",
        "description": "A sculptural lounge chair with soft upholstery and a beautifully relaxed silhouette.",
        "price": "369.00",
        "compare_at_price": "429.00",
        "stock": 5,
        "featured": True,
        "image_url": "https://images.unsplash.com/photo-1567538096630-e0c55bd6374c?auto=format&fit=crop&w=1000&q=80",
    },
    {
        "category": "living",
        "name": "Morrow Modular Sofa",
        "slug": "morrow-modular-sofa",
        "description": "Room to stretch out, gather around, and make your own. Designed for everyday comfort.",
        "price": "1249.00",
        "compare_at_price": "1499.00",
        "stock": 3,
        "featured": True,
        "image_url": "https://images.unsplash.com/photo-1555041469-a586c61ea9bc?auto=format&fit=crop&w=1000&q=80",
    },
    {
        "category": "living",
        "name": "Alba Oak Coffee Table",
        "slug": "alba-oak-coffee-table",
        "description": "A simple solid-oak centerpiece with gently rounded edges and a natural finish.",
        "price": "319.00",
        "compare_at_price": None,
        "stock": 7,
        "featured": True,
        "image_url": "https://images.unsplash.com/photo-1493663284031-b7e3aefcae8e?auto=format&fit=crop&w=1000&q=80",
    },
    {
        "category": "dining",
        "name": "Theo Dining Table",
        "slug": "theo-dining-table",
        "description": "A generous dining table made for long lunches and weeknight dinners alike.",
        "price": "699.00",
        "compare_at_price": "829.00",
        "stock": 2,
        "featured": True,
        "image_url": "https://images.unsplash.com/photo-1616486338812-3dadae4b4ace?auto=format&fit=crop&w=1000&q=80",
    },
    {
        "category": "seating",
        "name": "Mila Dining Chair",
        "slug": "mila-dining-chair",
        "description": "An easy-to-live-with dining chair with a curved back and natural wood frame.",
        "price": "179.00",
        "compare_at_price": "219.00",
        "stock": 8,
        "featured": False,
        "image_url": "https://images.unsplash.com/photo-1503602642458-232111445657?auto=format&fit=crop&w=1000&q=80",
    },
    {
        "category": "living",
        "name": "Rowan Sideboard",
        "slug": "rowan-sideboard",
        "description": "Quietly practical storage with clean lines and room for all the little things.",
        "price": "589.00",
        "compare_at_price": None,
        "stock": 4,
        "featured": False,
        "image_url": "https://images.unsplash.com/photo-1600210492486-724fe5c67fb0?auto=format&fit=crop&w=1000&q=80",
    },
    {
        "category": "lighting",
        "name": "Sol Floor Lamp",
        "slug": "sol-floor-lamp",
        "description": "Warm, ambient light with a slender profile that fits beside a favorite reading chair.",
        "price": "149.00",
        "compare_at_price": None,
        "stock": 10,
        "featured": False,
        "image_url": "https://images.unsplash.com/photo-1507473885765-e6ed057f782c?auto=format&fit=crop&w=1000&q=80",
    },
    {
        "category": "dining",
        "name": "Nora Bench",
        "slug": "nora-bench",
        "description": "A versatile timber bench for the dining table, entryway, or end of the bed.",
        "price": "249.00",
        "compare_at_price": "289.00",
        "stock": 6,
        "featured": False,
        "image_url": "https://images.unsplash.com/photo-1592078615290-033ee584e267?auto=format&fit=crop&w=1000&q=80",
    },
]


def seed_catalog(apps, schema_editor):
    Category = apps.get_model("store", "Category")
    Product = apps.get_model("store", "Product")
    database = schema_editor.connection.alias

    for name, slug in DEMO_CATEGORIES:
        Category.objects.using(database).get_or_create(slug=slug, defaults={"name": name})

    categories = {
        category.slug: category
        for category in Category.objects.using(database).filter(
            slug__in=[slug for _, slug in DEMO_CATEGORIES]
        )
    }
    for product in DEMO_PRODUCTS:
        defaults = product.copy()
        defaults["category"] = categories[defaults.pop("category")]
        Product.objects.using(database).get_or_create(
            slug=product["slug"], defaults=defaults
        )


class Migration(migrations.Migration):
    dependencies = [
        ("store", "0002_product_compare_at_price_product_featured"),
    ]

    operations = [
        migrations.RunPython(seed_catalog, migrations.RunPython.noop),
    ]
