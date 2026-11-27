from decimal import Decimal

import django.core.validators
from django.db import migrations, models


DEMO_PRODUCT_SLUGS = [
    "cove-lounge-chair",
    "morrow-modular-sofa",
    "alba-oak-coffee-table",
    "theo-dining-table",
    "mila-dining-chair",
    "rowan-sideboard",
    "sol-floor-lamp",
    "nora-bench",
]


def convert_demo_prices_to_ugx(apps, schema_editor):
    Product = apps.get_model("store", "Product")
    OrderItem = apps.get_model("store", "OrderItem")
    database = schema_editor.connection.alias
    rate = Decimal("3700")

    products = Product.objects.using(database).filter(slug__in=DEMO_PRODUCT_SLUGS)
    for product in products.iterator():
        product.price *= rate
        if product.compare_at_price is not None:
            product.compare_at_price *= rate
        product.save(update_fields=["price", "compare_at_price"])

    items = OrderItem.objects.using(database).filter(
        product__slug__in=DEMO_PRODUCT_SLUGS
    )
    for item in items.iterator():
        item.price *= rate
        item.save(update_fields=["price"])


class Migration(migrations.Migration):
    dependencies = [
        ("store", "0004_alter_orderitem_price_alter_product_compare_at_price_and_more"),
    ]

    operations = [
        migrations.RunPython(convert_demo_prices_to_ugx, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="product",
            name="price",
            field=models.DecimalField(
                decimal_places=0, max_digits=12, verbose_name="price (UGX)"
            ),
        ),
        migrations.AlterField(
            model_name="product",
            name="compare_at_price",
            field=models.DecimalField(
                blank=True,
                decimal_places=0,
                help_text="Optional original price. Set higher than the sale price to show a discount.",
                max_digits=12,
                null=True,
                validators=[django.core.validators.MinValueValidator(0)],
                verbose_name="compare-at price (UGX)",
            ),
        ),
        migrations.AlterField(
            model_name="orderitem",
            name="price",
            field=models.DecimalField(
                decimal_places=0, max_digits=12, verbose_name="price (UGX)"
            ),
        ),
    ]
