# python_api 根包：位于 library/ 下，可用 import/-> 按库的方式引入。
# 包自身的公开内容会并入根库，子包与子模块按目录结构逐级登记。

__all__ = ['API_VERSION', 'about']

API_VERSION = '1.0'


def about():
    return 'TanexScript python_api bridge'
