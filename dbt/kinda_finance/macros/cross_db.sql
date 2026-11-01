{#
  Cross-database macros — จุดเดียวที่ซ่อนความต่างระหว่าง DuckDB (dev) กับ BigQuery (prod)
  ใช้ adapter.dispatch เพื่อให้ dbt เลือก implementation ตาม target ปัจจุบัน
  กฎ: ถ้า SQL ใดใช้ฟังก์ชันที่ dialect ไม่เหมือนกัน ให้เพิ่ม macro ที่นี่ แทนการเขียน if/else ในโมเดล
#}

{% macro safe_divide(numerator, denominator) -%}
  {{ return(adapter.dispatch('safe_divide', 'kinda_finance')(numerator, denominator)) }}
{%- endmacro %}
{% macro default__safe_divide(numerator, denominator) -%}
  ({{ numerator }}) / nullif(({{ denominator }}), 0)
{%- endmacro %}
{% macro bigquery__safe_divide(numerator, denominator) -%}
  safe_divide({{ numerator }}, {{ denominator }})
{%- endmacro %}


{% macro month_start(date_col) -%}
  {{ return(adapter.dispatch('month_start', 'kinda_finance')(date_col)) }}
{%- endmacro %}
{% macro default__month_start(date_col) -%}
  cast(date_trunc('month', {{ date_col }}) as date)
{%- endmacro %}
{% macro bigquery__month_start(date_col) -%}
  date_trunc({{ date_col }}, month)
{%- endmacro %}


{% macro format_month(date_col) -%}
  {{ return(adapter.dispatch('format_month', 'kinda_finance')(date_col)) }}
{%- endmacro %}
{% macro default__format_month(date_col) -%}
  strftime({{ date_col }}, '%Y-%m')
{%- endmacro %}
{% macro bigquery__format_month(date_col) -%}
  format_date('%Y-%m', {{ date_col }})
{%- endmacro %}


{# ISO day of week: 1 = Monday ... 7 = Sunday #}
{% macro iso_dow(date_col) -%}
  {{ return(adapter.dispatch('iso_dow', 'kinda_finance')(date_col)) }}
{%- endmacro %}
{% macro default__iso_dow(date_col) -%}
  isodow({{ date_col }})
{%- endmacro %}
{% macro bigquery__iso_dow(date_col) -%}
  mod(extract(dayofweek from {{ date_col }}) + 5, 7) + 1
{%- endmacro %}


{% macro hour_of(ts_col) -%}
  {{ return(adapter.dispatch('hour_of', 'kinda_finance')(ts_col)) }}
{%- endmacro %}
{% macro default__hour_of(ts_col) -%}
  extract(hour from {{ ts_col }})
{%- endmacro %}
{% macro bigquery__hour_of(ts_col) -%}
  extract(hour from {{ ts_col }})
{%- endmacro %}


{% macro add_days(date_col, n) -%}
  {{ return(adapter.dispatch('add_days', 'kinda_finance')(date_col, n)) }}
{%- endmacro %}
{% macro default__add_days(date_col, n) -%}
  ({{ date_col }} + interval ({{ n }}) day)
{%- endmacro %}
{% macro bigquery__add_days(date_col, n) -%}
  date_add({{ date_col }}, interval {{ n }} day)
{%- endmacro %}


{# วันที่สุดท้ายของเดือน #}
{% macro month_end(date_col) -%}
  {{ return(adapter.dispatch('month_end', 'kinda_finance')(date_col)) }}
{%- endmacro %}
{% macro default__month_end(date_col) -%}
  last_day({{ date_col }})
{%- endmacro %}
{% macro bigquery__month_end(date_col) -%}
  last_day({{ date_col }})
{%- endmacro %}


{# สร้าง DATE จาก ปี-เดือน-วัน #}
{% macro make_date(y, m, d) -%}
  {{ return(adapter.dispatch('make_date', 'kinda_finance')(y, m, d)) }}
{%- endmacro %}
{% macro default__make_date(y, m, d) -%}
  make_date({{ y }}, {{ m }}, {{ d }})
{%- endmacro %}
{% macro bigquery__make_date(y, m, d) -%}
  date({{ y }}, {{ m }}, {{ d }})
{%- endmacro %}


{# เลือกชื่อ relation ของ bronze source — เผื่ออนาคตมี external table ชื่อต่าง #}
{% macro generate_schema_name(custom_schema_name, node) -%}
  {#- ใน dev ให้ schema = <target.schema>_<custom>  ใน prod ให้ใช้ custom ตรงๆ (kinda_staging, kinda_marts) -#}
  {%- set default_schema = target.schema -%}
  {%- if custom_schema_name is none -%}
    {{ default_schema }}
  {%- elif target.name == 'prod_bq' -%}
    kinda_{{ custom_schema_name | trim }}
  {%- else -%}
    {{ default_schema }}_{{ custom_schema_name | trim }}
  {%- endif -%}
{%- endmacro %}
