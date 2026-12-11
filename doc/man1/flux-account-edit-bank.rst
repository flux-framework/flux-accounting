.. flux-help-section: flux account

=========================
flux-account-edit-bank(1)
=========================


SYNOPSIS
========

**flux** **account** **edit-bank** BANK [OPTIONS]

DESCRIPTION
===========

.. program:: flux account edit-bank

:program:`flux account edit-bank` allows for the modifications of certain
fields for a given bank. The list of modifiable fields are as follows:

.. option:: --parent-bank

    The name of the parent bank. The destination bank must have no direct
    user associations, including inactive associations.

.. option:: --shares

    The amount of available resources their organization considers the bank 
    should be entitled to use relative to other competing banks.

.. option:: --priority

    An associated priority to be applied to jobs submitted under this bank.

.. option:: --ignore-older-than

    A timestamp to which older jobs will be ignored when calculating job
    usage; accepts multiple formats: seconds since epoch timestamp or human
    readable timestamp (e.g. ``01/01/2025``, ``2025-01-01 08:00:00``, ``Jan 1,
    2025 8am``)

EXAMPLES
--------

.. code-block:: console

    $ flux account edit-bank bankA --shares=100
